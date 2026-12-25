# Get started

`pyjuicebox` lets your application store a secret of up to 128 bytes and
recover it with a PIN. Juicebox calls the services that hold the registration
**realms**. Your provider chooses the realms and how many must respond.

## Install

Use CPython 3.10 or later:

```sh
python -m pip install pyjuicebox
```

The Python import name is `juicebox`. See [Installation](installation.md)
for supported platforms and source builds.

## What you need

| Input | Where to get it |
| --- | --- |
| Configuration | Your provider's JSON with realm addresses, IDs, thresholds and PIN hashing mode. |
| Tokens | Your authentication service supplies one JWT per realm for the same user. |
| PIN | The user's PIN as a string, including any leading zeros. |
| User info | The exact bytes your application supplied at registration, encoded as hex. Use `""` if it supplied no bytes. |

The `public_key` argument to `recover_key` holds **user info**. A hardware
realm's public key belongs in its configuration. Keep those two values separate.

## Recover an existing key

Pass the configuration and tokens to `JuiceboxClient`. The example below
assumes the original registration used **empty user info**. If your service
used a value, replace `""` with its hex encoding before calling `recover_key`.

```python
from juicebox import JuiceboxClient


async def recover(config, tokens, pin, *, version_override=None):
    client = JuiceboxClient(
        config=config,
        auth_tokens=tokens,
        version_override=version_override,
    )
    return await client.recover_key(public_key="", pin=pin)
```

The return value is the secret in lowercase hex. Keep the secret, PIN and
tokens out of logs. For repeated operations, reuse one client per user.

### Choose the reported version

Leave `version_override` unset to report the linked SDK version. If your
provider specifies `0.4.0`, call the function above like this from an async
function:

```python
key_hex = await recover(config, tokens, pin, version_override="0.4.0")
```

This sets the [reported SDK version](proxies.md#reported-sdk-version) for
that client. The installed SDK stays the same. You can run
[versions.py](examples/versions.py) to compare the versions without a
network request or credentials.

## Run the recovery example

Download [recover.py](examples/recover.py). It reads these environment
variables, prompts for a PIN and makes one recovery attempt. The script
reports success or an error without displaying the recovered key.

| Variable | Value |
| --- | --- |
| `JUICEBOX_CONFIG` | The [configuration JSON](configuration.md#use-your-providers-configuration) from your provider. |
| `JUICEBOX_TOKENS` | A JSON object mapping each realm ID to its JWT, without the `Bearer ` prefix. |
| `JUICEBOX_USER_INFO_HEX` | The original user info in hex. Set it explicitly to an empty string if unused. |
| `JUICEBOX_VERSION_OVERRIDE` | Optional. A version such as `0.4.0`. Leave unset for the SDK default. |
| `JUICEBOX_PROXY_URL` | Optional. An [HTTP(S) or SOCKS proxy](proxies.md). |

These variables are read by the example script. In your application, pass
the values directly to the client.

```sh
python recover.py
```

**A wrong PIN or mismatched user info can consume a guess.** If recovery
fails, check the [error code](api.md#errors) before trying again.

## Next steps

- [Register a secret, change a PIN, or delete a registration](secrets.md).
- [Configure realms, refresh tokens, or recover after a provider change](configuration.md).
- [Use a proxy or supply custom headers](proxies.md).
