"""Exercise real wreq connections against loopback proxy endpoints."""

import asyncio
import unittest
from email.parser import BytesHeaderParser

from juicebox import Configuration, JuiceboxClient, JuiceboxError, Realm


class ProxyTests(unittest.IsolatedAsyncioTestCase):
    async def test_http_proxy(self):
        await self._check_proxy("http")

    async def test_version_override_headers(self):
        await asyncio.gather(
            self._check_proxy("http", version_override="0.4.0"),
            self._check_proxy("http", version_override="1.2.3-rc.1", agent="my-app/1"),
            self._check_proxy("http"),
        )

    async def test_socks_proxies(self):
        for scheme in ("socks4", "socks4a", "socks5", "socks5h"):
            with self.subTest(scheme=scheme):
                await asyncio.wait_for(self._check_proxy(scheme), 10)

    async def _check_proxy(self, scheme, *, version_override=None, agent=None):
        connections = asyncio.Queue()
        server = await asyncio.start_server(
            lambda reader, writer: connections.put_nowait((reader, writer)),
            "127.0.0.1",
            0,
        )
        async with server:
            port = server.sockets[0].getsockname()[1]
            credentials = "u:p@" if scheme in ("http", "socks5h") else ""
            host = "localhost" if scheme in ("socks4a", "socks5h") else "127.0.0.1"
            realm = Realm("ba" * 16, f"http://{host}:1/")
            custom_headers = {"X-Example": "test"}
            if agent:
                custom_headers["User-Agent"] = agent
            client = JuiceboxClient(
                Configuration([realm], 1, 1),
                proxy_url=f"{scheme}://{credentials}127.0.0.1:{port}",
                custom_headers=custom_headers,
                version_override=version_override,
            )
            await client.set_auth_token(realm.id.upper(), "user-token")
            request = asyncio.create_task(client.recover_key("ab", "1234"))
            self.addCleanup(request.cancel)
            reader, writer = await asyncio.wait_for(connections.get(), 5)
            try:
                if scheme.startswith("socks4"):
                    await self._socks4(reader, writer, scheme)
                elif scheme.startswith("socks5"):
                    await self._socks5(reader, writer, scheme)
                target = b"http://127.0.0.1:1/req" if scheme == "http" else b"/req"
                self.assertEqual(
                    await reader.readline(), b"POST " + target + b" HTTP/1.1\r\n"
                )
                headers = BytesHeaderParser().parsebytes(
                    await reader.readuntil(b"\r\n\r\n")
                )
                await reader.readexactly(int(headers["Content-Length"]))
                self.assertEqual(headers["Authorization"], "Bearer user-token")
                version = version_override or client.sdk_version
                self.assertEqual(headers.get_all("X-Juicebox-Version"), [version])
                self.assertEqual(
                    headers.get_all("User-Agent"),
                    [agent or f"JuiceboxSdk-Rust/{version}"],
                )
                self.assertEqual(headers.get_all("X-Example"), ["test"])
                if scheme == "http":
                    self.assertEqual(headers["Proxy-Authorization"], "Basic dTpw")
                else:
                    self.assertNotIn("Proxy-Authorization", headers)
                writer.write(
                    b"HTTP/1.1 426 Upgrade Required\r\nContent-Length: 0\r\n\r\n"
                )
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()
            with self.assertRaises(JuiceboxError) as raised:
                await request
            self.assertEqual(raised.exception.code, "UpgradeRequired")
            self.assertIsNone(raised.exception.guesses_remaining)

    async def _socks4(self, reader, writer, scheme):
        self.assertEqual(await reader.readexactly(4), b"\x04\x01\x00\x01")
        if scheme == "socks4":
            self.assertEqual(await reader.readexactly(5), b"\x7f\x00\x00\x01\x00")
        else:
            self.assertEqual(await reader.readexactly(5), b"\x00\x00\x00\x01\x00")
            self.assertEqual(await reader.readuntil(b"\x00"), b"localhost\x00")
        writer.write(b"\x00\x5a\x00\x01\x7f\x00\x00\x01")
        await writer.drain()

    async def _socks5(self, reader, writer, scheme):
        version, count = await reader.readexactly(2)
        self.assertEqual(version, 5)
        methods = await reader.readexactly(count)
        if scheme == "socks5h":
            self.assertIn(2, methods)
            writer.write(b"\x05\x02")
            await writer.drain()
            self.assertEqual(await reader.readexactly(5), b"\x01\x01u\x01p")
            writer.write(b"\x01\x00")
            target = b"\x03\x09localhost"
        else:
            self.assertIn(0, methods)
            writer.write(b"\x05\x00")
            target = b"\x01\x7f\x00\x00\x01"
        await writer.drain()
        connect = b"\x05\x01\x00" + target + b"\x00\x01"
        self.assertEqual(await reader.readexactly(len(connect)), connect)
        writer.write(b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x01")
        await writer.drain()
