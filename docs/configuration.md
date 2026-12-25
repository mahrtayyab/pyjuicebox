# Realms and authentication

Create one `JuiceboxClient` per user. You can share the realm configuration
across users. Each client needs tokens for its own user.

## Use your provider's configuration

`config` accepts JSON text, a Python dictionary, or a `Configuration`
object. Pass a provider's JSON directly when available:

```python
from juicebox import JuiceboxClient

client = JuiceboxClient(config_json, auth_tokens=tokens)
```

If your provider specifies a [reported SDK version](proxies.md#reported-sdk-version),
pass `version_override` to `JuiceboxClient`. Keep it separate from the
configuration JSON. The setting applies to every realm used by this client,
including earlier configurations, and stays in effect when tokens refresh.

For example, a provider with one software realm could supply this JSON:

```json
{
  "realms": [
    {
      "id": "0102030405060708090a0b0c0d0e0f10",
      "address": "https://realm.example/"
    }
  ],
  "register_threshold": 1,
  "recover_threshold": 1,
  "pin_hashing_mode": "Standard2019"
}
```

Use your provider's values in place of the examples. To build the same
configuration in Python:

```python
from juicebox import Configuration, JuiceboxClient, Realm

realm = Realm(
    id="0102030405060708090a0b0c0d0e0f10",
    address="https://realm.example/",
)
config = Configuration([realm], register_threshold=1, recover_threshold=1)
tokens = {realm.id: user_jwt}
client = JuiceboxClient(config, auth_tokens=tokens)
```

For a hardware realm, include `public_key=realm_key_hex` in `Realm(...)`.
That value is the provider's 32-byte hardware key encoded as hex. Omit it
for a software realm.

`register_threshold` is the minimum number of realms that must store a
registration. `recover_threshold` is the minimum number that must agree to
recover it. For example, with three realms and thresholds of 3 and 2, all
three must accept registration and any two can recover the secret.

Keep the realm settings and PIN hashing mode used at registration. Changing
the hashing mode can make a correct PIN fail.

## Supply tokens

Use the realm ID as the mapping key and its raw JWT as the value. Each JWT
must be issued for that realm and identify the same user. Omit the `Bearer `
prefix. Keep token signing keys on your authentication server.

You can supply `auth_tokens` when creating the client or set each token before
the first operation. To replace an expired token on a client that uses a
mapping, call this inside an async function:

```python
await client.set_auth_token(realm.id, refreshed_jwt)
```

New calls use the updated token. Calls in progress keep their original tokens.

### Fetch tokens on demand

If your app already manages short-lived tokens, pass an async function as
`auth_token_provider`. In this example, `token_store` is your application's
token cache for one user:

```python
from juicebox import JuiceboxClient


def client_for_user(config, token_store, *, version_override=None):
    async def fetch_token(realm_id: str) -> str | None:
        return await token_store.get_valid_token(realm_id)

    return JuiceboxClient(
        config,
        auth_token_provider=fetch_token,
        version_override=version_override,
    )
```

The provider receives a lowercase, 32-character hex realm ID. It can return
a JWT or `None` if no token is available. A single operation can request
tokens several times and for multiple realms concurrently. Cache valid
tokens and refresh them in your provider. Use one authentication method
per client.

## Recover after a configuration change

If your service has changed realm configurations, supply earlier ones in
order from newest to oldest. Provide tokens for the realms in each
configuration you want to use.

```python
client = JuiceboxClient(
    current_config,
    auth_tokens=tokens,
    previous_configurations=[previous_config, oldest_config],
)
```

Recovery tries the next configuration only on `NotRegistered`. It stops on
success, an incorrect PIN, an authentication failure, or any other error.
It never automatically copies a recovered secret to the new realms.

Registration, PIN changes and deletion affect the current realms only.
An older registration can still be recoverable after deletion on the current
realms. See [Manage secrets](secrets.md) for how to replace a registration.
