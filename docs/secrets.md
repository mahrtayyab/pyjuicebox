# Manage secrets

The examples below use a [configured client](configuration.md) inside an
async function. Its tokens identify the registration you will read or change.

## Choose an input format

| Value | Hex methods | Byte methods |
| --- | --- | --- |
| PIN | A nonempty string, encoded as UTF-8 | Nonempty `bytes` |
| Secret | `private_key`, 2–256 hex characters | `secret`, 1–128 bytes |
| User info | `public_key`, hex or `""` | `info`, bytes or `b""` |
| Recovered secret | Lowercase hex from `recover_key` | Original bytes from `recover` |

Both formats access the same registration. Hex values use two digits per
byte, without a `0x` prefix, spaces or separators.

User info is additional input to PIN verification. It can be a stable user
identifier or another value chosen by your service. Changing it does not
create a separate registration. Match the original bytes exactly, including
an empty value if the service used none.

## Register a secret

**Registration replaces the existing secret for the authenticated user.**
Use a new account when trying the example. Keep a secure copy of the secret
until registration succeeds.

```python
await client.register_key(
    public_key=user_info_hex,
    pin=pin,
    private_key=key_hex,
    num_guesses=10,
)
```

`num_guesses` limits failed attempts before the registration locks. Choose a
limit that gives the user room for typing mistakes. The default is 10.

If the application already has bytes, pass them directly. For example, a
service that uses no user info can register a binary secret like this:

```python
await client.register(pin=pin.encode("utf-8"), secret=key_bytes, info=b"")
```

## Recover a secret

Use the format that matches your application's data. For an existing hex key:

```python
key_hex = await client.recover_key(public_key=user_info_hex, pin=pin)
```

For a byte registration that used no user info:

```python
key_bytes = await client.recover(pin=pin.encode("utf-8"), info=b"")
```

### Handle an incorrect PIN

A wrong PIN and mismatched user info can both produce `InvalidPin`. Check the
remaining guesses before asking the user to try again. Avoid automatic retries.

```python
from juicebox import JuiceboxError


async def recover_once(client, user_info_hex, pin):
    try:
        key = await client.recover_key(user_info_hex, pin)
    except JuiceboxError as error:
        if error.code != "InvalidPin":
            raise
        return None, error.guesses_remaining
    return key, None
```

Zero remaining guesses means the registration is locked. A PIN change
requires a separate copy of the secret. See the [error reference](api.md#errors)
for other failures.

## Change the PIN

Use a known copy of the key and choose a new guess limit. This replaces the
registration on the current realms:

```python
await client.reset_pin(user_info_hex, new_pin, key_hex, num_guesses=10)
```

For binary data, call `register` again with the new PIN bytes, the same
secret and the same user info.

## Delete a registration

Confirm the user wants to delete their secret before calling:

```python
await client.delete_key()
```

Deletion uses the client's tokens and requires no PIN. It affects every realm
in the current configuration. If the service has used other realms, review
[earlier configurations](configuration.md#recover-after-a-configuration-change)
separately.
