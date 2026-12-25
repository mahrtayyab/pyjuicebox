# API reference

```python
from juicebox import Configuration, JuiceboxClient, JuiceboxError, Realm
```

## JuiceboxClient

```text
JuiceboxClient(
    config,
    auth_tokens=None,
    *,
    previous_configurations=(),
    auth_token_provider=None,
    proxy_url=None,
    custom_headers=None,
    version_override=None,
)
```

Create a client for one user. Construction validates the configuration and
connection settings. Network operations are asynchronous.

| Argument | Accepted values |
| --- | --- |
| `config` | A `Configuration`, a mapping in SDK format or a JSON string. |
| `auth_tokens` | A mapping of realm IDs to raw JWT strings. You can also set tokens individually. |
| `previous_configurations` | A sequence of earlier configurations, newest first. Each accepts the same forms as `config`. |
| `auth_token_provider` | An async callable receiving a realm ID and returning a JWT or `None`. Mutually exclusive with static tokens. |
| `proxy_url` | An HTTP(S) or SOCKS [proxy URL](proxies.md). `None` connects directly. |
| `custom_headers` | A mapping of HTTP header names to string values. |
| `version_override` | Optional [version reported to realms](proxies.md#reported-sdk-version), such as `"0.4.0"`. Defaults to the linked SDK version. |

`client.config` is the current configuration. `client.previous_configurations`
is a tuple of configurations used only for recovery after `NotRegistered`.
See [Realms and authentication](configuration.md) for examples.

### Authentication

`await client.set_auth_token(realm_id, token)` sets or replaces a static JWT
for subsequent calls. The ID must belong to a current or earlier realm.
Returns `True`. Supply a token for every realm in each configuration you use.

### Hex methods

| Method | Result |
| --- | --- |
| `await client.register_key(public_key, pin, private_key, num_guesses=10)` | Replaces the registration and returns `True`. |
| `await client.recover_key(public_key, pin)` | Returns the secret as a lowercase hex `str`. |
| `await client.reset_pin(public_key, new_pin, private_key, num_guesses=10)` | Re-registers a known secret under a new PIN and returns `True`. |
| `await client.delete_key()` | Deletes the current registration and returns `True`. |

`public_key` is hex-encoded user info. Use `""` when the service uses no
user info. `pin` and `new_pin` are nonempty strings encoded as UTF-8.
`private_key` encodes 1–128 bytes as hex.

### Byte methods

| Method | Result |
| --- | --- |
| `await client.register(pin, secret, info, num_guesses=10)` | Replaces the registration and returns `True`. |
| `await client.recover(pin, info)` | Returns the secret as `bytes`. |
| `await client.delete()` | Same operation and return value as `delete_key()`. |

`pin`, `secret` and `info` are `bytes`. The PIN must be nonempty, the secret
must be 1–128 bytes, and user info can be `b""`.

For both formats, `num_guesses` is an integer from 1 to 65535. Registration,
PIN changes and deletion use only the current configuration. See
[Manage secrets](secrets.md) for examples and precautions.

## Realm

`Realm(id, address, public_key=None)` describes one service endpoint.

| Field | Format |
| --- | --- |
| `id` | A 16-byte realm ID encoded as 32 hex digits. Hyphenated IDs are accepted. |
| `address` | HTTPS base URL. HTTP is allowed only for loopback addresses. |
| `public_key` | Hardware realm key as 64 hex digits. Omit for software realms. |

## Configuration

`Configuration(realms, register_threshold, recover_threshold, pin_hashing_mode="Standard2019")`

The configuration keeps an immutable copy of the `Realm` sequence. The
client accepts 1–255 distinct realm IDs. `recover_threshold` must be a strict
majority of the realms, and `register_threshold` must be between
`recover_threshold` and the realm count, inclusive. Use your provider's PIN
hashing mode consistently. `FastInsecure` is for tests only.

| Method | Result |
| --- | --- |
| `Configuration.from_dict(data)` | Reads an SDK configuration mapping. |
| `Configuration.from_json(text)` | Reads SDK configuration JSON. |
| `config.to_json()` | Returns configuration JSON without authentication tokens. |

## Errors

Invalid values and missing static tokens raise `ValueError`. A wrong argument
type can raise `TypeError`. SDK failures raise `JuiceboxError`, a subclass
of `RuntimeError`. Check `error.code` to decide what to do next.

| `error.code` | Recommended action |
| --- | --- |
| `InvalidPin` | Check the original user info. Ask the user to retry only if `error.guesses_remaining` is positive. Zero means the registration is locked. |
| `NotRegistered` | Check the user and realm configuration. No complete registration was found. |
| `InvalidAuth` | Obtain a valid token for the correct user and realm. |
| `UpgradeRequired` | Upgrade `pyjuicebox` to a release supported by the realm. |
| `RateLimitExceeded` | Wait before sending another request. |
| `Transient` | Check connectivity and service availability. A failed recovery can still consume a guess. |
| `Assertion` | Check inputs and update the client. If the problem persists, contact your provider. |

`error.guesses_remaining` is `None` for every code except `InvalidPin`.
If the authentication provider raises an exception that prevents
authentication, the client propagates that exception.

## Versions

| Value | Meaning | Affected by `version_override` |
| --- | --- | --- |
| `juicebox.__version__` | Installed `pyjuicebox` package version | No |
| `juicebox.get_sdk_version()` or `client.sdk_version` | Linked Juicebox SDK version | No |
| `client.reported_version` | Read-only value sent in `X-Juicebox-Version` | Yes |

The [version override](proxies.md#reported-sdk-version) also sets the version
in the default `User-Agent`. A custom `User-Agent` takes precedence.
