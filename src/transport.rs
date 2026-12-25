use std::collections::HashMap;
use std::error::Error;
use std::sync::OnceLock;
use std::time::Duration;

use async_trait::async_trait;
use juicebox_sdk::{http, JUICEBOX_VERSION_HEADER};
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::PyResult;
use url::Url;
use wreq::header::{HeaderMap, HeaderName, HeaderValue, AUTHORIZATION, PROXY_AUTHORIZATION};
use wreq::tls::trust::CertStore;
use wreq::{Client, Method, Proxy};

use crate::errors::record_failure;

#[derive(Clone)]
pub struct Transport(Client);

fn trusted_roots() -> PyResult<Option<CertStore>> {
    // wreq's bundled roots omit locally trusted CAs. Reuse the OS store across
    // clients, but read explicit CA overrides at each client construction.
    static SYSTEM_ROOTS: OnceLock<CertStore> = OnceLock::new();
    let custom =
        std::env::var_os("SSL_CERT_FILE").is_some() || std::env::var_os("SSL_CERT_DIR").is_some();
    if !custom {
        if let Some(store) = SYSTEM_ROOTS.get() {
            return Ok(Some(store.clone()));
        }
    }

    let roots = rustls_native_certs::load_native_certs();
    if roots.certs.is_empty() {
        if custom {
            return Err(PyValueError::new_err(
                "No CA certificates found in SSL_CERT_FILE or SSL_CERT_DIR",
            ));
        }
        // Retain wreq's public roots on systems without a native CA bundle.
        return Ok(None);
    }
    let store = CertStore::from_der_certs(&roots.certs)
        .map_err(|_| PyRuntimeError::new_err("Could not initialize the TLS trust store"))?;
    if !custom {
        let _ = SYSTEM_ROOTS.set(store.clone());
    }
    Ok(Some(store))
}

// Never forward raw errors, URLs, headers, or response bodies to Python.
fn describe(error: &wreq::Error) -> &'static str {
    if error.is_timeout() {
        return "HTTP request timed out";
    }
    if error.is_proxy_auth() {
        return "Proxy authentication failed";
    }
    if error.is_dns() {
        return "DNS lookup failed";
    }
    // wreq wraps BoringSSL handshake failures in a connection error.
    let mut cause = error.source();
    while let Some(err) = cause {
        if let Some(stack) = err.downcast_ref::<btls::error::ErrorStack>() {
            return if stack
                .errors()
                .iter()
                .any(|e| e.reason() == Some("CERTIFICATE_VERIFY_FAILED"))
            {
                "TLS certificate verification failed"
            } else {
                "TLS handshake failed"
            };
        }
        cause = err.source();
    }
    if error.is_proxy_connect() {
        "Proxy connection failed"
    } else if error.is_tls() {
        "TLS handshake failed"
    } else if error.is_connect() {
        "Connection failed"
    } else if error.is_body() || error.is_decode() {
        "Failed to read the HTTP response body"
    } else if error.is_connection_reset() {
        "Connection reset"
    } else {
        "HTTP request failed"
    }
}

fn proxy(value: &str) -> PyResult<Proxy> {
    // Never include the URL in errors: it may contain proxy credentials.
    let invalid = || PyValueError::new_err("Expected an HTTP(S), SOCKS4(A) or SOCKS5(H) proxy URL");
    let url = Url::parse(value).map_err(|_| invalid())?;
    if !url.has_host()
        || !matches!(
            url.scheme(),
            "http" | "https" | "socks4" | "socks4a" | "socks5" | "socks5h"
        )
        || url.port() == Some(0)
        || !matches!(url.path(), "" | "/")
        || url.query().is_some()
        || url.fragment().is_some()
    {
        return Err(invalid());
    }
    if matches!(url.scheme(), "socks4" | "socks4a")
        && (!url.username().is_empty() || url.password().is_some())
    {
        return Err(PyValueError::new_err(
            "SOCKS4 proxies do not support credentials",
        ));
    }
    Proxy::all(url.as_str()).map_err(|_| invalid())
}

impl Transport {
    pub fn new(
        proxy_url: Option<&str>,
        custom_headers: Option<HashMap<String, String>>,
        reported_version: &str,
    ) -> PyResult<Self> {
        semver::Version::parse(reported_version).map_err(|_| {
            PyValueError::new_err("version_override must be a semantic version such as 0.4.0")
        })?;
        let version_header = HeaderValue::try_from(reported_version)
            .map_err(|_| PyValueError::new_err("Invalid version_override header value"))?;
        let mut headers = HeaderMap::new();
        headers.insert(JUICEBOX_VERSION_HEADER, version_header);
        for (name, value) in custom_headers.unwrap_or_default() {
            let name = HeaderName::try_from(name)
                .map_err(|_| PyValueError::new_err("Invalid HTTP header name"))?;
            if name == AUTHORIZATION || name == PROXY_AUTHORIZATION || headers.contains_key(&name) {
                return Err(PyValueError::new_err("Reserved or duplicate HTTP header"));
            }
            let value = HeaderValue::try_from(value)
                .map_err(|_| PyValueError::new_err("Invalid HTTP header value"))?;
            headers
                .try_insert(name, value)
                .map_err(|_| PyValueError::new_err("Too many HTTP headers"))?;
        }
        let mut builder = Client::builder()
            .timeout(Duration::from_secs(30))
            .redirect(wreq::redirect::Policy::none())
            .no_proxy()
            .user_agent(format!("JuiceboxSdk-Rust/{reported_version}"))
            .default_headers(headers);
        if let Some(url) = proxy_url {
            builder = builder.proxy(proxy(url)?);
        }
        if let Some(store) = trusted_roots()? {
            builder = builder.tls_cert_store(store);
        }
        builder
            .build()
            .map(Self)
            .map_err(|_| PyRuntimeError::new_err("Could not initialize the HTTP client"))
    }

    async fn try_send(&self, request: http::Request) -> wreq::Result<http::Response> {
        let method = match request.method {
            http::Method::Get => Method::GET,
            http::Method::Put => Method::PUT,
            http::Method::Post => Method::POST,
            http::Method::Delete => Method::DELETE,
        };
        let mut builder = self.0.request(method, request.url);
        for (name, value) in request.headers {
            builder = builder.header(name, value);
        }
        if let Some(body) = request.body {
            builder = builder.body(body);
        }
        if let Some(timeout) = request.timeout {
            builder = builder.timeout(timeout);
        }
        let response = builder.send().await?;
        if !response.status().is_success() {
            record_failure(format!("HTTP {}", response.status().as_u16()));
        }
        Ok(http::Response {
            status_code: response.status().as_u16(),
            headers: response
                .headers()
                .iter()
                .filter_map(|(key, value)| Some((key.to_string(), value.to_str().ok()?.to_owned())))
                .collect(),
            body: response.bytes().await?.to_vec(),
        })
    }
}

#[async_trait]
impl http::Client for Transport {
    async fn send(&self, request: http::Request) -> Option<http::Response> {
        match self.try_send(request).await {
            Ok(response) => Some(response),
            Err(err) => {
                record_failure(describe(&err).to_owned());
                None
            }
        }
    }
}
