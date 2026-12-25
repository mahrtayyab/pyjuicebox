"""Stateful async Juicebox client."""

from __future__ import annotations

from binascii import unhexlify
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

from .configuration import Configuration
from .juicebox import SDK_VERSION, Client as _Client

_Config = Configuration | Mapping[str, Any] | str


def _configuration(value: _Config) -> Configuration:
    if isinstance(value, Configuration):
        return value
    if isinstance(value, str):
        return Configuration.from_json(value)
    return Configuration.from_dict(value)


def _decode_hex(value: str, name: str) -> bytes:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a hex string")
    try:
        return unhexlify(value)
    except ValueError:
        raise ValueError(f"{name} must be valid hex") from None


class JuiceboxError(RuntimeError):
    """A Juicebox operation failed. Only InvalidPin sets guesses_remaining."""

    def __init__(self, code: str, guesses_remaining: int | None = None) -> None:
        self.code = code
        self.guesses_remaining = guesses_remaining
        super().__init__(code, guesses_remaining)

    def __str__(self) -> str:
        if self.guesses_remaining is None:
            return self.code
        return f"{self.code} ({self.guesses_remaining} guesses remaining)"


class JuiceboxClient:
    """Register and recover secrets for one user.

    Supply a token for each realm or an async auth_token_provider(realm_id).
    For recovery after a provider change, list previous_configurations newest first.
    version_override changes the version this client reports in HTTP headers.
    """

    sdk_version: str = SDK_VERSION

    def __init__(
        self,
        config: _Config,
        auth_tokens: Mapping[str, str] | None = None,
        *,
        previous_configurations: Sequence[_Config] = (),
        auth_token_provider: Callable[[str], Awaitable[str | None]] | None = None,
        proxy_url: str | None = None,
        custom_headers: Mapping[str, str] | None = None,
        version_override: str | None = None,
    ) -> None:
        if auth_token_provider is not None:
            if auth_tokens is not None:
                raise ValueError("Choose either auth_tokens or auth_token_provider")
            if not callable(auth_token_provider):
                raise TypeError("auth_token_provider must be callable")
        self._config = _configuration(config)
        self._previous = tuple(_configuration(c) for c in previous_configurations)
        headers = None if custom_headers is None else dict(custom_headers)
        self._client = _Client(
            self._config.to_json(),
            proxy_url,
            headers,
            [c.to_json() for c in self._previous],
            auth_token_provider,
            version_override=version_override,
        )
        if auth_tokens is not None:
            for realm_id, token in auth_tokens.items():
                self._client.set_auth_token(realm_id, token)

    @property
    def config(self) -> Configuration:
        """The current configuration for all operations."""
        return self._config

    @property
    def previous_configurations(self) -> tuple[Configuration, ...]:
        """Earlier configurations consulted only after NotRegistered."""
        return self._previous

    @property
    def reported_version(self) -> str:
        """The X-Juicebox-Version sent to realms. Defaults to sdk_version."""
        return self._client.reported_version

    async def set_auth_token(self, realm_id: str, token: str) -> bool:
        """Update a realm's JWT for future calls when using static tokens."""
        self._client.set_auth_token(realm_id, token)
        return True

    async def register(
        self, pin: bytes, secret: bytes, info: bytes, num_guesses: int = 10
    ) -> bool:
        """Store or replace a 1–128 byte secret using the SDK's byte inputs."""
        if type(num_guesses) is not int or not 1 <= num_guesses <= 65535:
            raise ValueError("num_guesses must be an integer from 1 to 65535")

        return await self._client.register(pin, secret, info, num_guesses)

    async def recover(self, pin: bytes, info: bytes) -> bytes:
        """Recover the original secret bytes using the same PIN and user info."""
        return await self._client.recover(pin, info)

    async def delete(self) -> bool:
        """Delete the user's registration on the current realms only."""
        return await self._client.delete()

    async def register_key(
        self, public_key: str, pin: str, private_key: str, num_guesses: int = 10
    ) -> bool:
        """Store or replace a 1–128 byte hex secret.

        Pass the provider's hex user info as public_key, or "" if unused.
        """
        if not 2 <= len(private_key) <= 256:
            raise ValueError("private_key must encode 1 to 128 bytes")
        return await self.register(
            str.encode(pin),
            _decode_hex(private_key, "private_key"),
            _decode_hex(public_key, "public_key"),
            num_guesses,
        )

    async def recover_key(self, public_key: str, pin: str) -> str:
        """Return lowercase hex. Use the original PIN and hex user info (possibly "")."""
        secret = await self.recover(
            str.encode(pin), _decode_hex(public_key, "public_key")
        )
        return secret.hex()

    async def reset_pin(
        self, public_key: str, new_pin: str, private_key: str, num_guesses: int = 10
    ) -> bool:
        """Re-register a known secret with a new PIN and guess limit."""
        return await self.register_key(public_key, new_pin, private_key, num_guesses)

    async def delete_key(self) -> bool:
        """Delete the current registration, as with delete()."""
        return await self.delete()
