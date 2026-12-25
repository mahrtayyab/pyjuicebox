"""End-to-end checks against an ephemeral, in-memory Juicebox software realm."""

import asyncio
import base64
import hmac
import json
import os
import secrets
import socket
import time
import unittest

from juicebox import Configuration, JuiceboxClient, JuiceboxError, Realm


def _realm_token(realm_id, signing_key):
    def encode(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=")

    now = int(time.time())
    claims = {
        "iss": "test",
        "sub": "alice",
        "aud": realm_id,
        "nbf": now,
        "exp": now + 300,
    }
    header = encode(b'{"alg":"HS256","kid":"test:1"}')
    payload = header + b"." + encode(json.dumps(claims).encode())
    signature = hmac.digest(signing_key.encode(), payload, "sha256")
    return (payload + b"." + encode(signature)).decode()


@unittest.skipUnless(
    os.environ.get("JB_SW_REALM"), "Set JB_SW_REALM to a jb-sw-realm binary"
)
class SoftwareRealmTests(unittest.IsolatedAsyncioTestCase):
    async def test_register_recover_reset_delete(self):
        await self._check_round_trip(secrets.token_hex(32))

    async def test_empty_user_info(self):
        await self._check_round_trip("")

    async def _start_realm(self):
        realm_id = secrets.token_hex(16)
        signing_key = secrets.token_hex(32)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        process = await asyncio.create_subprocess_exec(
            os.environ["JB_SW_REALM"],
            "-provider",
            "memory",
            "-id",
            realm_id,
            "-port",
            str(port),
            env={
                **os.environ,
                "TENANT_SECRETS": json.dumps({"test": {"1": signing_key}}),
            },
            stdout=asyncio.subprocess.DEVNULL,
        )

        async def stop_realm():
            if process.returncode is None:
                process.terminate()
            await process.wait()

        self.addAsyncCleanup(stop_realm)
        for _ in range(100):
            if process.returncode is not None:
                self.fail(f"Software realm exited with code {process.returncode}")
            try:
                _, writer = await asyncio.open_connection("127.0.0.1", port)
            except ConnectionRefusedError:
                await asyncio.sleep(0.05)
            else:
                writer.close()
                await writer.wait_closed()
                break
        else:
            self.fail("Software realm failed to start")

        realm = Realm(realm_id, f"http://127.0.0.1:{port}/")
        return realm, _realm_token(realm_id, signing_key)

    async def _check_round_trip(self, public_key):
        realm, token = await self._start_realm()
        realm_id = realm.id
        client = JuiceboxClient(Configuration([realm], 1, 1), {realm_id: token})
        secret = secrets.token_hex(128)
        self.assertTrue(await client.register_key(public_key, "1234", secret, 4))
        with self.assertRaises(JuiceboxError) as raised:
            await client.recover_key(public_key, "wrong")
        self.assertEqual(raised.exception.code, "InvalidPin")
        self.assertEqual(raised.exception.guesses_remaining, 3)
        self.assertEqual(await client.recover_key(public_key, "1234"), secret)
        self.assertTrue(await client.reset_pin(public_key, "5678", secret))
        await client.set_auth_token(realm_id, "expired")
        with self.assertRaises(JuiceboxError) as raised:
            await client.recover_key(public_key, "5678")
        self.assertEqual(raised.exception.code, "InvalidAuth")
        await client.set_auth_token(realm_id, token)
        self.assertEqual(await client.recover_key(public_key, "5678"), secret)
        self.assertTrue(await client.delete_key())
        with self.assertRaises(JuiceboxError) as raised:
            await client.recover_key(public_key, "5678")
        self.assertEqual(raised.exception.code, "NotRegistered")

    async def test_bytes_and_hex_interoperate(self):
        realm, token = await self._start_realm()
        config = Configuration([realm], 1, 1, "FastInsecure")
        client = JuiceboxClient(config, {realm.id: token})
        secret, info = b"\xff\x00\x81", b"\x00user\xfe"
        pin = "001é"
        await client.register(pin.encode(), secret, info)
        self.assertEqual(
            await client.recover_key(info.hex().upper(), pin), secret.hex()
        )
        await client.register_key("", pin, secret.hex().upper())
        self.assertEqual(await client.recover(pin.encode(), b""), secret)
        await client.register(b"\xff\x00", secret, info, num_guesses=1)
        self.assertEqual(await client.recover(b"\xff\x00", info), secret)
        for user_info in (b"", info):
            with self.assertRaises(JuiceboxError) as raised:
                await client.recover(b"\xff\x00", user_info)
            self.assertEqual(raised.exception.code, "InvalidPin")
            self.assertEqual(raised.exception.guesses_remaining, 0)

    async def test_previous_configurations_only_after_not_registered(self):
        first, first_token = await self._start_realm()
        second, second_token = await self._start_realm()
        current, current_token = await self._start_realm()
        oldest = Configuration([first], 1, 1, "FastInsecure")
        previous = Configuration([second], 1, 1, "FastInsecure")
        config = Configuration([current], 1, 1, "FastInsecure")
        await JuiceboxClient(oldest, {first.id: first_token}).register(b"1", b"a", b"")
        await JuiceboxClient(previous, {second.id: second_token}).register(
            b"1", b"b", b""
        )
        client = JuiceboxClient(
            config,
            {current.id: current_token, first.id: first_token},
            previous_configurations=[previous.to_json(), oldest],
        )
        with self.assertRaisesRegex(ValueError, second.id):
            await client.recover(b"1", b"")
        await client.set_auth_token(second.id, second_token)
        self.assertEqual(await client.recover(b"1", b""), b"b")
        await client.register(b"2", b"c", b"", num_guesses=3)
        with self.assertRaises(JuiceboxError) as raised:
            await client.recover(b"1", b"")
        self.assertEqual(raised.exception.code, "InvalidPin")
        self.assertEqual(raised.exception.guesses_remaining, 2)
        await client.set_auth_token(current.id, "expired")
        with self.assertRaises(JuiceboxError) as raised:
            await client.recover(b"1", b"")
        self.assertEqual(raised.exception.code, "InvalidAuth")
        await client.set_auth_token(current.id, current_token)
        self.assertEqual(await client.recover(b"2", b""), b"c")
        self.assertTrue(await client.delete())
        self.assertEqual(await client.recover(b"1", b""), b"b")

    async def test_provider_called_on_demand_for_hardware_fallback(self):
        realm, token = await self._start_realm()
        old = Realm(secrets.token_hex(16), "http://127.0.0.1:1/", "09" + "00" * 31)
        calls = []

        async def fetch(realm_id):
            calls.append(realm_id)
            return token if realm_id == realm.id else None

        client = JuiceboxClient(
            Configuration([realm], 1, 1, "FastInsecure"),
            previous_configurations=[Configuration([old], 1, 1)],
            auth_token_provider=fetch,
        )
        await client.register_key("", "1234", "fe")
        self.assertEqual(await client.recover_key("", "1234"), "fe")
        await client.delete_key()
        self.assertNotIn(old.id, calls)
        with self.assertRaises(JuiceboxError) as raised:
            await client.recover_key("", "1234")
        self.assertEqual(raised.exception.code, "InvalidAuth")
        self.assertEqual(calls[-2:], [realm.id, old.id])

    async def test_provider_and_threshold_across_realms(self):
        pairs = [await self._start_realm() for _ in range(3)]
        config = Configuration([realm for realm, _ in pairs], 3, 2, "FastInsecure")
        tokens = {realm.id: token for realm, token in pairs}

        async def fetch(realm_id):
            return tokens.get(realm_id)

        client = JuiceboxClient(config, auth_token_provider=fetch)
        await client.register(b"pin", b"secret", b"info")
        del tokens[config.realms[0].id]
        self.assertEqual(await client.recover(b"pin", b"info"), b"secret")
        del tokens[config.realms[1].id]
        with self.assertRaises(JuiceboxError) as raised:
            await client.recover(b"pin", b"info")
        self.assertEqual(raised.exception.code, "InvalidAuth")
