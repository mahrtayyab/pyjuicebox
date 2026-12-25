"""Async bindings for the Juicebox Rust SDK."""

from .client import JuiceboxClient, JuiceboxError
from .configuration import Configuration, Realm
from .juicebox import __version__

__all__ = [
    "Configuration",
    "JuiceboxClient",
    "JuiceboxError",
    "Realm",
    "get_sdk_version",
    "__version__",
]


def get_sdk_version() -> str:
    """Return the version of the Rust SDK linked into this build."""
    return JuiceboxClient.sdk_version
