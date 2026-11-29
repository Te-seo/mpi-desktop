#![forbid(unsafe_code)]

mod port;

use num_bigint::BigUint;
use pyo3::exceptions::{PyOverflowError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyInt, PyString, PyStringMethods};

/// Preserve Python's decimal digit limit, Unicode digits and underscore rules
/// for inputs outside the kernel's usual ASCII unsigned counter format.
fn counter(py: Python<'_>, field: &str) -> PyResult<Option<BigUint>> {
    if field.len() <= 20
        && let Ok(value) = field.parse::<u64>()
    {
        return Ok(Some(value.into()));
    }
    match py.get_type::<PyInt>().call1((field,)) {
        Ok(value) => match value.extract::<BigUint>() {
            Ok(n) => Ok(Some(n)),
            Err(e) if e.is_instance_of::<PyOverflowError>(py) => Ok(None),
            Err(e) => Err(e),
        },
        Err(e) if e.is_instance_of::<PyValueError>(py) => Ok(None),
        Err(e) => Err(e),
    }
}

/// Sum non-loopback RX and TX byte counters. Missing data yields (None, None).
#[pyfunction]
fn parse_proc_net_dev(
    py: Python<'_>,
    text: &Bound<'_, PyString>,
) -> PyResult<(Option<BigUint>, Option<BigUint>)> {
    // An unpaired surrogate cannot be whitespace, a digit, ':' or part of 'lo'.
    let totals = port::sum_counters(&text.to_string_lossy(), |field| counter(py, field))?;
    Ok(totals.unzip())
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(parse_proc_net_dev, m)?)
}
