use std::cell::RefCell;
use std::collections::BTreeSet;
use std::future::Future;

use pyo3::exceptions::PyConnectionError;
use pyo3::prelude::*;

pyo3::import_exception!(juicebox, JuiceboxError);

// Both SDK callbacks return Option. Keep their errors local to one operation,
// including the parallel requests to different realms.
#[derive(Default)]
pub struct Diagnostics {
    transport: BTreeSet<String>,
    provider: Option<PyErr>,
}

tokio::task_local! {
    static FAILURES: RefCell<Diagnostics>;
}

pub fn record_failure(detail: String) {
    FAILURES.with(|failures| failures.borrow_mut().transport.insert(detail));
}

pub fn record_provider_error(error: PyErr) {
    FAILURES.with(|failures| {
        failures.borrow_mut().provider.get_or_insert(error);
    });
}

pub async fn with_diagnostics<T, E>(
    operation: impl Future<Output = Result<T, E>>,
) -> Result<T, (E, Diagnostics)> {
    FAILURES
        .scope(RefCell::default(), async {
            operation
                .await
                .map_err(|err| (err, FAILURES.with(RefCell::take)))
        })
        .await
}

pub fn sdk_error((err, failures): (impl std::fmt::Display, Diagnostics)) -> PyErr {
    let code = err.to_string();
    if code == "InvalidAuth" {
        if let Some(error) = failures.provider {
            return error;
        }
    }
    let include_cause = code == "Transient" && !failures.transport.is_empty();
    let exc = JuiceboxError::new_err(code);
    if include_cause {
        let detail = failures
            .transport
            .into_iter()
            .collect::<Vec<_>>()
            .join("; ");
        Python::attach(|py| exc.set_cause(py, Some(PyConnectionError::new_err(detail))));
    }
    exc
}
