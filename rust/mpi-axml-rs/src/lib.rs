//! PyO3 interface for MPI's Android application-label parser.
#![forbid(unsafe_code)]

mod port;

use pyo3::prelude::*;
use pyo3::types::{PyAnyMethods, PyBytes, PyBytesMethods, PyInt, PyString};

#[pyfunction]
fn parse_application_label<'py>(
    py: Python<'py>,
    axml: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    if axml.len()? < 8 {
        return Ok(None);
    }
    let bytes = axml.cast::<PyBytes>()?;
    Ok(
        port::parse_application_label(bytes.as_bytes()).map(|label| match label {
            port::Label::Text(text) => PyString::new(py, &text).into_any(),
            port::Label::Reference(id) => PyInt::new(py, id).into_any(),
        }),
    )
}

#[pyfunction]
fn resolve_resource_string(
    arsc: &Bound<'_, PyAny>,
    res_id: &Bound<'_, PyAny>,
) -> PyResult<Option<String>> {
    if !res_id.is_truthy()? || arsc.len()? < 12 {
        return Ok(None);
    }
    let bytes = arsc.cast::<PyBytes>()?;
    // Ordinary unsigned Android resource IDs need no Python arithmetic.
    // The Python reference masks the fields of negative or arbitrarily large integers.
    let id = match res_id.extract::<u32>() {
        Ok(id) => id,
        Err(_) => res_id
            .call_method1("__and__", (u32::MAX,))?
            .extract::<u32>()?,
    };
    Ok(port::resolve_resource_string(bytes.as_bytes(), id))
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(parse_application_label, m)?)?;
    m.add_function(wrap_pyfunction!(resolve_resource_string, m)?)?;
    Ok(())
}
