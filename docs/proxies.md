# Proxies and headers

By default, `JuiceboxClient` connects directly to the realms and ignores
system proxy settings. To use a proxy, pass its URL when creating the client.
These settings apply to all realm requests from that client.

```python
from juicebox import JuiceboxClient

client = JuiceboxClient(
    config,
    auth_tokens=tokens,
    proxy_url="https://proxy.example:8443",
    custom_headers={"X-Application": "my-app"},
)
```

## Choose a proxy

| Scheme | How it connects | Username and password |
| --- | --- | --- |
| `http://` | HTTP tunnel to the HTTPS realm | Yes |
| `https://` | TLS connection to the proxy, then a tunnel to the realm | Yes |
| `socks4://` | Local DNS lookup, IPv4 | No |
| `socks4a://` | Proxy DNS lookup | No |
| `socks5://` | Local DNS lookup | Yes |
| `socks5h://` | Proxy DNS lookup | Yes |

Use a proxy URL with a hostname and port. Leave out paths, query strings and
fragments. For example, to resolve realm hostnames at a SOCKS5 proxy:

```python
client = JuiceboxClient(
    config, auth_tokens=tokens, proxy_url="socks5h://proxy.example:1080"
)
```

## Authenticate to a proxy

Load credentials from your application's secret store. Percent-encode the
username and password separately so characters such as `@` and `:` are
handled correctly.

```python
from urllib.parse import quote

user = quote(proxy_username, safe="")
password = quote(proxy_password, safe="")
proxy_url = f"https://{user}:{password}@proxy.example:8443"
client = JuiceboxClient(config, auth_tokens=tokens, proxy_url=proxy_url)
```

Keep the full proxy URL private. Use a trusted proxy and a secure connection
to it. A proxy that decrypts HTTPS traffic can read authentication tokens.

## Certificates

The client verifies server certificates and hostnames using trusted
certificate authorities. If your organization uses a private authority, add
it to your system's trust store, or set `SSL_CERT_FILE` or `SSL_CERT_DIR`
before creating the client. An explicit certificate bundle must contain the
authorities needed for both the proxy and the realms.

## Custom headers

`custom_headers` accepts a mapping of names to string values. Every configured
realm can see these headers. Supply realm tokens through [authentication
settings](configuration.md#supply-tokens).

Header names are case-insensitive. `Authorization`, `Proxy-Authorization`
and `X-Juicebox-Version` are reserved. Use `version_override` to set the
reported SDK version. Create a new client to change its proxy or headers.

## Reported SDK version

By default, the client reports the linked Juicebox SDK version. Set
`version_override` on an individual client if your provider specifies a
different value. The option works with direct connections and proxies.

```python
from juicebox import JuiceboxClient

default_client = JuiceboxClient(config, auth_tokens=tokens)
assert default_client.reported_version == default_client.sdk_version

client = JuiceboxClient(
    config,
    auth_tokens=tokens,
    version_override="0.4.0",
)
assert client.reported_version == "0.4.0"
assert client.sdk_version == default_client.sdk_version
```

This client sends `X-Juicebox-Version: 0.4.0` to all its realms. Its default
`User-Agent` also uses `0.4.0`. A custom `User-Agent` takes precedence.

The override changes HTTP headers only. The installed SDK and its protocol
stay the same. If a realm requires newer functionality, upgrade the package.

Use a semantic version string such as `"0.4.0"` or `"1.2.3-rc.1"`. An empty
string, `"v0.4.0"` or `"0.4"` raises `ValueError` at construction. Omit
`version_override` or pass `None` to use the default. See the
[offline example](examples/versions.py) to check these values locally.
