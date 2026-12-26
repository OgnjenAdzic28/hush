//! Only the local CLI reads workflow files. The caller chooses the folder.
use hush_core::workflow;
use std::path::Path;

pub fn list(folder: &Path) -> Result<String, String> {
    let entries = std::fs::read_dir(folder).map_err(|e| e.to_string())?;
    let mut lines = Vec::new();
    for entry in entries {
        let entry = entry.map_err(|e| e.to_string())?;
        let path = entry.path();
        if path.extension().is_none_or(|ext| ext != "hush")
            || !entry.file_type().map_err(|e| e.to_string())?.is_file()
        {
            continue;
        }
        let source =
            std::fs::read_to_string(&path).map_err(|e| format!("{}: {e}", path.display()))?;
        let params = workflow::parameters(&source)
            .map_err(|e| format!("{}: {e}", path.display()))?
            .into_iter()
            .collect::<Vec<_>>()
            .join(" ");
        lines.push(format!("{} {}\n", path.display(), params));
    }
    lines.sort();
    Ok(lines.concat())
}

pub fn run<P: hush_core::Platform>(
    engine: &mut hush_engine::Engine<P>,
    args: &[String],
) -> Result<String, String> {
    let (path, params) = args
        .split_first()
        .ok_or("run needs FILE.hush [NAME=VALUE ...]")?;
    let source = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
    let program = workflow::bind(&source, params)?;
    let run = engine.test(&program, None).map_err(|e| e.to_string())?;
    if let Some(failure) = run.failure {
        return Err(format!(
            "stopped at line {}: {}",
            failure.line, failure.reason
        ));
    }
    Ok(format!(
        "{}/{} lines in {} ms\n",
        run.ran,
        run.of,
        run.elapsed.as_millis()
    ))
}
