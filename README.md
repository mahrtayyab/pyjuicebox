# pyjuicebox

Store and recover PIN-protected secrets from Python with the
[Juicebox SDK](https://github.com/juicebox-systems/juicebox-sdk).
The async client accepts bytes or hex strings and supports HTTP(S) and SOCKS proxies.

[Documentation](https://mahrtayyab.github.io/pyjuicebox_docs/) ·
[API reference](https://mahrtayyab.github.io/pyjuicebox_docs/api/)

## Install

Use CPython 3.10 or later. Install `pyjuicebox` and import `juicebox`.

```sh
python -m pip install pyjuicebox
```

## Recover a key

Get the realm configuration and a mapping of realm IDs to JWTs from your
service. Use the PIN and user info from the original registration.

```python
from juicebox import JuiceboxClient


async def recover_key(config, tokens, pin, user_info_hex, *, version_override=None):
    client = JuiceboxClient(
        config, auth_tokens=tokens, version_override=version_override
    )
    return await client.recover_key(public_key=user_info_hex, pin=pin)
```

Pass `""` for `user_info_hex` if the registration used no user info. The result
is a lowercase hex string. An incorrect PIN or user info can use up a guess.

By default, the client reports the linked SDK version. If your provider
specifies `0.4.0`, pass `version_override="0.4.0"` when creating the client.
This changes the [HTTP headers](https://mahrtayyab.github.io/pyjuicebox_docs/proxies/#reported-sdk-version) only.

**Examples:** [Check versions offline](https://mahrtayyab.github.io/pyjuicebox_docs/examples/versions.py) ·
[Recover a key](https://mahrtayyab.github.io/pyjuicebox_docs/examples/recover.py) ·
[Example setup](https://mahrtayyab.github.io/pyjuicebox_docs/#run-the-recovery-example)

## Install from source

After installing the [build prerequisites](https://mahrtayyab.github.io/pyjuicebox_docs/installation/#build-prerequisites),
run these commands in a Git checkout with your virtual environment active:

```sh
git submodule update --init sdk
python -m pip install .
```

## Guides

[Get started](https://mahrtayyab.github.io/pyjuicebox_docs/) ·
[Realms and authentication](https://mahrtayyab.github.io/pyjuicebox_docs/configuration/) ·
[Manage secrets](https://mahrtayyab.github.io/pyjuicebox_docs/secrets/) ·
[Proxies and headers](https://mahrtayyab.github.io/pyjuicebox_docs/proxies/)

[MIT license](LICENSE) · [Juicebox SDK license](LICENSE-JUICEBOX)
