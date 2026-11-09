//! Python bindings: `import tibetan_particles_rs`. Same names and character offsets as the
//! Python package `tibetan_particles`.
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;

fn to_py(e: crate::Error) -> PyErr {
    PyRuntimeError::new_err(e.to_string())
}

/// [(start, end, found, expected)] with character offsets.
#[pyfunction]
#[pyo3(signature = (text, use_botok=None))]
fn genitive_edits(text: &str, use_botok: Option<bool>) -> PyResult<Vec<(usize, usize, String, String)>> {
    let edits = crate::genitive_edits(text, use_botok).map_err(to_py)?;
    Ok(edits.into_iter().map(|e| (e.start, e.end, e.found, e.expected)).collect())
}

#[pyfunction]
#[pyo3(signature = (text, use_botok=None))]
fn fix_genitive_particles(text: &str, use_botok: Option<bool>) -> PyResult<String> {
    crate::fix_genitive_particles(text, use_botok).map_err(to_py)
}

#[pyfunction]
fn has_botok() -> bool {
    crate::has_botok()
}

#[pymodule]
fn tibetan_particles_rs(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(genitive_edits, m)?)?;
    m.add_function(wrap_pyfunction!(fix_genitive_particles, m)?)?;
    m.add_function(wrap_pyfunction!(has_botok, m)?)?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
