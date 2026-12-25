use std::collections::HashMap;
use std::sync::Arc;

use async_trait::async_trait;
use juicebox_sdk::{AuthToken, AuthTokenManager, Configuration, RealmId};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3_async_runtimes::tokio::into_future;

use crate::errors::record_provider_error;

#[derive(Clone)]
pub enum Auth {
    Tokens(Arc<HashMap<RealmId, AuthToken>>),
    Provider(Arc<Py<PyAny>>),
}

fn token(value: String) -> PyResult<AuthToken> {
    if value.is_empty() || !value.bytes().all(|b| b.is_ascii_graphic()) {
        return Err(PyValueError::new_err(
            "Expected a nonempty ASCII auth token without spaces",
        ));
    }
    Ok(AuthToken::from(value))
}

impl Auth {
    pub fn new(provider: Option<Py<PyAny>>) -> Self {
        match provider {
            Some(provider) => Self::Provider(Arc::new(provider)),
            None => Self::Tokens(Arc::default()),
        }
    }

    pub fn set_token(&mut self, id: RealmId, value: String) -> PyResult<()> {
        let Self::Tokens(tokens) = self else {
            return Err(PyValueError::new_err(
                "Cannot set static tokens when using auth_token_provider",
            ));
        };
        let token = token(value)?;
        Arc::make_mut(tokens).insert(id, token);
        Ok(())
    }

    pub fn check(&self, config: &Configuration) -> Result<(), RealmId> {
        if let Self::Tokens(tokens) = self {
            for realm in &config.realms {
                if !tokens.contains_key(&realm.id) {
                    return Err(realm.id);
                }
            }
        }
        Ok(())
    }
}

async fn fetch(provider: &Py<PyAny>, realm: &RealmId) -> PyResult<Option<AuthToken>> {
    let future = Python::attach(|py| {
        let awaitable = provider.bind(py).call1((format!("{realm:?}"),))?;
        if !awaitable.hasattr("__await__")? {
            return Err(PyTypeError::new_err(
                "auth_token_provider must return an awaitable",
            ));
        }
        into_future(awaitable)
    })?;
    let result = future.await?;
    let value = Python::attach(|py| result.extract::<Option<String>>(py))?;
    value.map(token).transpose()
}

#[async_trait]
impl AuthTokenManager for Auth {
    async fn get(&self, realm: &RealmId) -> Option<AuthToken> {
        match self {
            Self::Tokens(tokens) => tokens.get(realm).cloned(),
            Self::Provider(provider) => match fetch(provider, realm).await {
                Ok(token) => token,
                Err(error) => {
                    record_provider_error(error);
                    None
                }
            },
        }
    }
}
