"""Value objects for Juicebox realm configuration."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Realm:
    """One provider endpoint. Supply its 32-byte hex key for a hardware realm."""

    id: str
    address: str
    public_key: str | None = None


@dataclass(frozen=True, slots=True)
class Configuration:
    """A reusable realm set and its registration and recovery thresholds."""

    realms: Sequence[Realm]
    register_threshold: int
    recover_threshold: int
    pin_hashing_mode: str = "Standard2019"

    def __post_init__(self) -> None:
        realms = tuple(self.realms)
        if not all(isinstance(realm, Realm) for realm in realms):
            raise TypeError("realms must contain Realm objects")
        object.__setattr__(self, "realms", realms)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Configuration:
        """Read the realm settings from a provider's configuration."""
        try:
            return cls(
                realms=[
                    Realm(realm["id"], realm["address"], realm.get("public_key"))
                    for realm in data["realms"]
                ],
                register_threshold=data["register_threshold"],
                recover_threshold=data["recover_threshold"],
                pin_hashing_mode=data.get("pin_hashing_mode", "Standard2019"),
            )
        except (KeyError, TypeError) as exc:
            raise ValueError("Invalid Juicebox configuration") from exc

    @classmethod
    def from_json(cls, data: str) -> Configuration:
        """Read the configuration JSON supplied by a realm provider."""
        return cls.from_dict(json.loads(data))

    def to_json(self) -> str:
        """Export SDK configuration JSON, omitting keys for software realms."""
        data = asdict(self)
        for realm in data["realms"]:
            if realm["public_key"] is None:
                del realm["public_key"]
        return json.dumps(data)
