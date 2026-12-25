"""Recover an existing key once. See the Get started guide for setup."""

import asyncio
import json
import os
from getpass import getpass

from juicebox import JuiceboxClient, JuiceboxError


async def recover() -> str:
    tokens = json.loads(os.environ["JUICEBOX_TOKENS"])
    if not isinstance(tokens, dict):
        raise ValueError("Expected a mapping of realm IDs to tokens")

    client = JuiceboxClient(
        config=os.environ["JUICEBOX_CONFIG"],
        auth_tokens=tokens,
        proxy_url=os.environ.get("JUICEBOX_PROXY_URL"),
        version_override=os.environ.get("JUICEBOX_VERSION_OVERRIDE"),
    )
    return await client.recover_key(
        public_key=os.environ["JUICEBOX_USER_INFO_HEX"],
        pin=getpass("PIN: "),
    )


def main() -> None:
    try:
        asyncio.run(recover())
    except KeyError as error:
        raise SystemExit(f"Set {error.args[0]} before running this example.") from None
    except (TypeError, ValueError):
        raise SystemExit(
            "Check the configuration, tokens, user info and options."
        ) from None
    except JuiceboxError as error:
        if error.code == "InvalidPin":
            raise SystemExit(
                f"PIN or user info did not match. Guesses remaining: {error.guesses_remaining}."
            ) from None
        raise SystemExit(f"Recovery failed: {error.code}.") from None
    print("Recovery succeeded.")


if __name__ == "__main__":
    main()
