import asyncio
import json
import unittest
from contextvars import ContextVar
from importlib.metadata import version

import juicebox
from juicebox import Configuration, JuiceboxClient, JuiceboxError, Realm


REALM_ID = "ba" * 16
REALM = {"id": REALM_ID, "address": "http://127.0.0.1:1/"}
CONFIG = {
    "realms": [REALM],
    "register_threshold": 1,
    "recover_threshold": 1,
    "pin_hashing_mode": "Standard2019",
}


class ClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = JuiceboxClient(CONFIG, {REALM_ID: "test-token"})

    def test_configuration_is_reusable_and_immutable(self):
        realms = [Realm(**REALM)]
        config = Configuration(realms, register_threshold=1, recover_threshold=1)
        realms.clear()
        self.assertEqual(config, self.client.config)
        self.assertEqual(JuiceboxClient(config.to_json()).config, config)
        self.assertEqual(Configuration.from_json(config.to_json()), config)
        self.assertEqual(juicebox.__version__, version("pyjuicebox"))
        self.assertEqual(self.client.sdk_version, juicebox.get_sdk_version())

    def test_sdk_configuration_format(self):
        hardware = dict(REALM, id="cc" * 16, public_key="ab" * 32)
        data = CONFIG | {"realms": [dict(REALM, region="us"), hardware]}
        config = Configuration.from_dict(data)
        self.assertEqual(json.loads(config.to_json())["realms"], [REALM, hardware])
        previous = [self.client.config, json.dumps(CONFIG), CONFIG]
        client = JuiceboxClient(CONFIG, previous_configurations=previous)
        previous.clear()
        self.assertEqual(client.previous_configurations, (self.client.config,) * 3)

    def test_configuration_checked_at_construction(self):
        for changes in (
            {"realms": []},
            {"realms": [REALM, REALM], "register_threshold": 2, "recover_threshold": 2},
            {"realms": [REALM, dict(REALM, id="bb" * 16)]},
            {"realms": [dict(REALM, public_key="aa")]},
            {"realms": [dict(REALM, address="http://realm.example/")]},
            {"register_threshold": 0},
            {"register_threshold": 2},
            {"recover_threshold": 0},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                JuiceboxClient(CONFIG | changes)
        with self.assertRaises(ValueError):
            JuiceboxClient("invalid json")
        with self.assertRaises(ValueError):
            JuiceboxClient(CONFIG, previous_configurations=[CONFIG | {"realms": []}])

    async def test_keys_and_guess_budget(self):
        for key in ("", "abc", "not-hex!", "ff" * 129):
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(ValueError, "private_key"),
            ):
                await self.client.register_key("aa", "1234", key)
        for guesses in (0, -1, True, 65536):
            with (
                self.subTest(guesses=guesses),
                self.assertRaisesRegex(ValueError, "num_guesses"),
            ):
                await self.client.reset_pin("aa", "1234", "bb", guesses)
        for key in ("a", "zz", "  "):
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(ValueError, "public_key"),
            ):
                await self.client.recover_key(key, "1234")
        with self.assertRaisesRegex(ValueError, "PIN"):
            await self.client.recover_key("", "")

    async def test_byte_input_validation(self):
        for secret in (b"", b"a" * 129):
            with (
                self.subTest(size=len(secret)),
                self.assertRaisesRegex(ValueError, "secret"),
            ):
                await self.client.register(b"1234", secret, b"")
        with self.assertRaisesRegex(ValueError, "PIN"):
            await self.client.recover(b"", b"")
        with self.assertRaises(TypeError):
            await self.client.register(b"1234", "ab", b"")
        with self.assertRaises(TypeError):
            await self.client.recover(b"1234", "ab")
        with self.assertRaisesRegex(ValueError, "num_guesses"):
            await self.client.register(b"1234", b"a", b"", 0)

    async def test_token_provider_validation(self):
        async def unavailable(realm_id):
            return None

        with self.assertRaisesRegex(ValueError, "auth_token_provider"):
            JuiceboxClient(CONFIG, {}, auth_token_provider=unavailable)
        with self.assertRaises(TypeError):
            JuiceboxClient(CONFIG, auth_token_provider=42)
        client = JuiceboxClient(CONFIG, auth_token_provider=unavailable)
        with self.assertRaisesRegex(ValueError, "auth_token_provider"):
            await client.set_auth_token(REALM_ID, "token")
        with self.assertRaises(JuiceboxError) as raised:
            await client.recover_key("", "1234")
        self.assertEqual(raised.exception.code, "InvalidAuth")
        sync = JuiceboxClient(CONFIG, auth_token_provider=lambda realm_id: "token")
        with self.assertRaisesRegex(TypeError, "awaitable"):
            await sync.delete()

    async def test_token_provider_errors_are_local_to_each_call(self):
        mode = ContextVar("mode")

        async def fetch(realm_id):
            self.assertEqual(realm_id, REALM_ID)
            await asyncio.sleep(0)
            if mode.get() == "error":
                raise LookupError("token unavailable")
            return "invalid token"

        client = JuiceboxClient(CONFIG, auth_token_provider=fetch)

        async def run(value):
            mode.set(value)
            await client.delete_key()

        failed, invalid = await asyncio.gather(
            run("error"), run("invalid"), return_exceptions=True
        )
        self.assertIsInstance(failed, LookupError)
        self.assertIsInstance(invalid, ValueError)
        self.assertNotIn("invalid token", str(invalid))

    async def test_tokens_are_per_client_and_required_for_every_realm(self):
        other = JuiceboxClient(self.client.config)
        with self.assertRaisesRegex(ValueError, REALM_ID):
            await other.delete_key()
        with self.assertRaisesRegex(ValueError, "realm_id"):
            await other.set_auth_token("ff", "token")
        with self.assertRaisesRegex(ValueError, "realm_id"):
            await other.set_auth_token("ff" * 16, "token")
        with self.assertRaises(ValueError):
            await other.set_auth_token(REALM_ID, "invalid\r\ntoken")
        second = dict(REALM, id="cc" * 16)
        config = dict(
            CONFIG, realms=[REALM, second], register_threshold=2, recover_threshold=2
        )
        client = JuiceboxClient(config, {REALM_ID: "test-token"})
        with self.assertRaisesRegex(ValueError, second["id"]):
            await client.register_key("aa", "1234", "bb")

    def test_reported_version_is_per_client(self):
        linked = juicebox.get_sdk_version()
        client = JuiceboxClient(CONFIG, version_override="0.4.0")
        self.assertEqual(client.reported_version, "0.4.0")
        self.assertEqual(self.client.reported_version, linked)
        self.assertEqual(JuiceboxClient(CONFIG).reported_version, linked)
        self.assertEqual(client.sdk_version, linked)
        self.assertEqual(juicebox.get_sdk_version(), linked)
        self.assertEqual(juicebox.__version__, version("pyjuicebox"))

    def test_invalid_version_overrides(self):
        for value in ("", "0.4", "v0.4.0", " 0.4.0", "0.4.0\r\nX-Test: value"):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ValueError, "version_override"),
            ):
                JuiceboxClient(CONFIG, version_override=value)
        with self.assertRaises(TypeError):
            JuiceboxClient(CONFIG, version_override=4)
        with self.assertRaisesRegex(ValueError, "Reserved"):
            JuiceboxClient(
                CONFIG,
                version_override="0.4.0",
                custom_headers={"X-Juicebox-Version": "0.5.0"},
            )

    def test_invalid_transport_options(self):
        for headers in (
            {"authorization": "Bearer other-user"},
            {"Proxy-Authorization": "other-proxy"},
            {"x-juicebox-version": "incorrect"},
            {"Bad Header": "value"},
            {"X-Example": "injected\r\nheader"},
        ):
            with self.subTest(headers=headers), self.assertRaises(ValueError):
                JuiceboxClient(CONFIG, custom_headers=headers)
        for url in (
            "ftp://user:private@127.0.0.1:9000",
            "socks5://",
            "socks4://user:private@localhost:1080",
            "http://localhost:0",
            "http://localhost:65536",
            "http://localhost:8080/extra",
        ):
            with (
                self.subTest(url=url),
                self.assertRaisesRegex(ValueError, "prox") as exc,
            ):
                JuiceboxClient(CONFIG, proxy_url=url)
            self.assertNotIn("private", str(exc.exception))
