"""Verify TLS through an HTTP tunnel and the errors exposed by the Rust transport."""

import asyncio
import os
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from juicebox import Configuration, JuiceboxClient, JuiceboxError, Realm


class ProxyHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_CONNECT(self):
        if self.path == "auth.invalid:443":
            self.send_error(407)
            return
        self.send_response_only(200)
        self.end_headers()
        try:
            with self.server.tls.wrap_socket(self.connection, server_side=True) as conn:
                ProxyHandler(conn, self.client_address, self.server)
        except ssl.SSLError:
            # Expected when the client rejects our test certificate.
            pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_error(426 if isinstance(self.connection, ssl.SSLSocket) else 503)


class TransportTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.proxy = ThreadingHTTPServer(("127.0.0.1", 0), ProxyHandler)
        cls.addClassCleanup(cls.proxy.server_close)
        thread = threading.Thread(target=cls.proxy.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.proxy.shutdown)

    def client(self, address):
        realm = Realm("ab" * 16, address)
        port = self.proxy.server_port
        return JuiceboxClient(
            Configuration([realm], 1, 1),
            {realm.id: "test-token"},
            proxy_url=f"http://user:private@127.0.0.1:{port}",
        )

    async def test_transient_causes_are_sanitized_and_scoped_to_the_call(self):
        auth = self.client("https://auth.invalid/")
        unavailable = self.client("http://127.0.0.1:1/sensitive/")
        errors = await asyncio.gather(
            auth.recover_key("ab", "1234"),
            unavailable.register_key("ab", "1234", "cd"),
            unavailable.delete_key(),
            return_exceptions=True,
        )
        for error, cause in zip(
            errors, ("Proxy authentication failed", "HTTP 503", "HTTP 503")
        ):
            self.assertIsInstance(error, JuiceboxError)
            self.assertEqual(error.code, "Transient")
            self.assertIsNone(error.guesses_remaining)
            self.assertIsInstance(error.__cause__, ConnectionError)
            self.assertEqual(str(error.__cause__), cause)

    def test_empty_explicit_ca_store_fails_closed(self):
        with tempfile.TemporaryDirectory() as empty:
            with patch.dict(os.environ, SSL_CERT_DIR=empty, SSL_CERT_FILE=""):
                with self.assertRaisesRegex(ValueError, "CA certificates"):
                    self.client("https://realm.invalid/")

    @unittest.skipUnless(shutil.which("openssl"), "requires the OpenSSL CLI")
    async def test_tls_trust_and_hostname_through_connect(self):
        with tempfile.TemporaryDirectory() as folder:
            cert = Path(folder) / "cert.pem"
            key = Path(folder) / "key.pem"
            await asyncio.to_thread(
                subprocess.run,
                [
                    "openssl",
                    "req",
                    "-x509",
                    "-newkey",
                    "rsa:2048",
                    "-nodes",
                    "-days",
                    "1",
                    "-subj",
                    "/CN=realm.invalid",
                    "-addext",
                    "subjectAltName=DNS:realm.invalid",
                    "-keyout",
                    key,
                    "-out",
                    cert,
                ],
                capture_output=True,
                check=True,
            )
            self.proxy.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.proxy.tls.load_cert_chain(cert, key)
            untrusted = self.client("https://realm.invalid/")
            with patch.dict(os.environ, SSL_CERT_FILE=str(cert), SSL_CERT_DIR=""):
                trusted = self.client("https://realm.invalid/")
                wrong_host = self.client("https://wrong.invalid/")

            for client in (untrusted, wrong_host):
                with self.assertRaises(JuiceboxError) as raised:
                    await client.recover_key("ab", "1234")
                self.assertEqual(raised.exception.code, "Transient")
                self.assertEqual(
                    str(raised.exception.__cause__),
                    "TLS certificate verification failed",
                )

            with self.assertRaises(JuiceboxError) as raised:
                await trusted.recover_key("ab", "1234")
            self.assertEqual(raised.exception.code, "UpgradeRequired")
            self.assertIsNone(raised.exception.__cause__)
