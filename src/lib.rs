mod auth;
mod errors;
mod transport;

use std::collections::{HashMap, HashSet};
use std::sync::Arc;

use auth::Auth;
use errors::{sdk_error, with_diagnostics, JuiceboxError};
use juicebox_sdk::{
    ClientBuilder, Configuration, Pin, Policy, RealmId, RecoverError, TokioSleeper, UserInfo,
    UserSecret,
};
use pyo3::class::{PyTraverseError, PyVisit};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use pyo3_async_runtimes::tokio::future_into_py;
use transport::Transport;

type SdkClient = juicebox_sdk::Client<TokioSleeper, Transport, Auth>;

// The SDK builder asserts these invariants. Reject bad Python input before calling it.
fn configuration(json: &str) -> PyResult<Configuration> {
    let config = Configuration::from_json(json)
        .map_err(|e| PyValueError::new_err(format!("Invalid configuration: {e}")))?;
    let n = config.realms.len();
    if !(1..=255).contains(&n) {
        return Err(PyValueError::new_err("Expected between 1 and 255 realms"));
    }
    if config.recover_threshold <= n as u32 / 2
        || config.recover_threshold > config.register_threshold
        || config.register_threshold > n as u32
    {
        return Err(PyValueError::new_err(
            "Expected realm count / 2 < recover_threshold <= register_threshold <= realm count",
        ));
    }
    let mut ids = HashSet::new();
    for realm in &config.realms {
        if !ids.insert(realm.id) {
            return Err(PyValueError::new_err("Realm IDs must be unique"));
        }
        if realm.public_key.as_ref().is_some_and(|key| key.len() != 32) {
            return Err(PyValueError::new_err("Realm public keys must be 32 bytes"));
        }
        let addr = &realm.address;
        let local = matches!(addr.host_str(), Some("localhost" | "127.0.0.1" | "[::1]"));
        if !(addr.scheme() == "https" || (addr.scheme() == "http" && local)) {
            return Err(PyValueError::new_err(
                "Realm addresses must use HTTPS or local HTTP",
            ));
        }
    }
    Ok(config)
}

fn credentials(pin: &[u8], info: &[u8]) -> PyResult<(Pin, UserInfo)> {
    if pin.is_empty() {
        return Err(PyValueError::new_err("PIN cannot be empty"));
    }
    Ok((Pin::from(pin.to_vec()), UserInfo::from(info.to_vec())))
}

// SDK 0.3.7 allocates hardware session slots only for the primary configuration.
// Give each configuration its own sessions, sharing HTTP and the auth snapshot.
struct SdkClients {
    current: SdkClient,
    previous: Vec<Result<SdkClient, RealmId>>,
}

fn missing_token(id: RealmId) -> PyErr {
    PyValueError::new_err(format!("Missing auth token for realm {id:?}"))
}

impl SdkClients {
    async fn recover(&self, pin: &Pin, info: &UserInfo) -> PyResult<UserSecret> {
        let mut client = &self.current;
        let mut previous = self.previous.iter();
        loop {
            match with_diagnostics(client.recover(pin, info)).await {
                Ok(secret) => return Ok(secret),
                Err((RecoverError::NotRegistered, _)) => match previous.next() {
                    Some(Ok(next)) => client = next,
                    Some(Err(id)) => return Err(missing_token(*id)),
                    None => return Err(JuiceboxError::new_err("NotRegistered")),
                },
                Err((RecoverError::InvalidPin { guesses_remaining }, _)) => {
                    return Err(JuiceboxError::new_err(("InvalidPin", guesses_remaining)));
                }
                Err(err) => return Err(sdk_error(err)),
            }
        }
    }
}

#[pyclass(module = "juicebox")]
struct Client {
    config: Configuration,
    previous: Vec<Configuration>,
    transport: Transport,
    #[pyo3(get)]
    reported_version: String,
    auth: Auth,
    sdk: Option<Arc<SdkClients>>,
}

impl Client {
    fn sdk(&mut self) -> PyResult<Arc<SdkClients>> {
        if let Some(client) = &self.sdk {
            return Ok(Arc::clone(client));
        }
        let build = |config: &Configuration| {
            self.auth.check(config)?;
            Ok(ClientBuilder::new()
                .configuration(config.clone())
                .auth_token_manager(self.auth.clone())
                .http(self.transport.clone())
                .tokio_sleeper()
                .build())
        };
        let client = Arc::new(SdkClients {
            current: build(&self.config).map_err(missing_token)?,
            // Missing tokens for older realms matter only if recovery reaches them.
            previous: self.previous.iter().map(build).collect(),
        });
        self.sdk = Some(Arc::clone(&client));
        Ok(client)
    }
}

#[pymethods]
impl Client {
    #[new]
    #[pyo3(signature = (
        config_json, proxy_url, custom_headers, previous_configurations, auth_token_provider,
        *, version_override=None
    ))]
    fn new(
        config_json: &str,
        proxy_url: Option<&str>,
        custom_headers: Option<HashMap<String, String>>,
        previous_configurations: Vec<String>,
        auth_token_provider: Option<Py<PyAny>>,
        version_override: Option<&str>,
    ) -> PyResult<Self> {
        let reported_version = version_override.unwrap_or(juicebox_sdk::VERSION);
        Ok(Self {
            config: configuration(config_json)?,
            previous: previous_configurations
                .iter()
                .map(|json| configuration(json))
                .collect::<PyResult<_>>()?,
            transport: Transport::new(proxy_url, custom_headers, reported_version)?,
            reported_version: reported_version.to_owned(),
            auth: Auth::new(auth_token_provider),
            sdk: None,
        })
    }

    fn __traverse__(&self, visit: PyVisit<'_>) -> Result<(), PyTraverseError> {
        if let Auth::Provider(provider) = &self.auth {
            visit.call(provider.as_ref())?;
        }
        Ok(())
    }

    fn __clear__(&mut self) {
        self.sdk = None;
        self.auth = Auth::new(None);
    }

    fn set_auth_token(&mut self, realm_id: &str, token: String) -> PyResult<()> {
        let id = realm_id
            .parse()
            .map_err(|_| PyValueError::new_err("realm_id must encode 16 bytes of hex"))?;
        if !std::iter::once(&self.config)
            .chain(&self.previous)
            .any(|config| config.realms.iter().any(|realm| realm.id == id))
        {
            return Err(PyValueError::new_err(
                "realm_id is not in any client configuration",
            ));
        }
        self.auth.set_token(id, token)?;
        // In-flight calls retain their snapshot. New ones start fresh SDK sessions
        // with the updated tokens while sharing the same HTTP connection pool.
        self.sdk = None;
        Ok(())
    }

    fn register<'py>(
        &mut self,
        py: Python<'py>,
        pin: &[u8],
        secret: &[u8],
        info: &[u8],
        num_guesses: u16,
    ) -> PyResult<Bound<'py, PyAny>> {
        let (pin, info) = credentials(pin, info)?;
        if !(1..=128).contains(&secret.len()) {
            return Err(PyValueError::new_err("secret must contain 1 to 128 bytes"));
        }
        let secret = UserSecret::from(secret.to_vec());
        let client = self.sdk()?;
        future_into_py(py, async move {
            with_diagnostics(
                client
                    .current
                    .register(&pin, &secret, &info, Policy { num_guesses }),
            )
            .await
            .map_err(sdk_error)?;
            Ok(true)
        })
    }

    fn recover<'py>(
        &mut self,
        py: Python<'py>,
        pin: &[u8],
        info: &[u8],
    ) -> PyResult<Bound<'py, PyAny>> {
        let (pin, info) = credentials(pin, info)?;
        let client = self.sdk()?;
        future_into_py(py, async move {
            let secret = client.recover(&pin, &info).await?;
            Ok(Python::attach(|py| {
                PyBytes::new(py, secret.expose_secret()).unbind()
            }))
        })
    }

    fn delete<'py>(&mut self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        let client = self.sdk()?;
        future_into_py(py, async move {
            with_diagnostics(client.current.delete())
                .await
                .map_err(sdk_error)?;
            Ok(true)
        })
    }
}

#[pymodule]
fn juicebox(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<Client>()?;
    module.add("__version__", env!("CARGO_PKG_VERSION"))?;
    module.add("SDK_VERSION", juicebox_sdk::VERSION)
}
