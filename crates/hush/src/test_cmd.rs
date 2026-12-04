//! `hush test`: runs test files (or every `.hush` file in a folder), each in
//! a fresh session. A failed test leaves the window's outline, a picture and,
//! with `--record`, a movie in the results folder. `--repeat N` runs each one
//! N times, so a test that passes only some of the time shows as flaky.
//! `--report` also writes `junit.xml` for CI and `report.html` for people.
//! Any failure, flaky ones included, fails the command.

use std::path::{Path, PathBuf};

use hush_core::Platform;
use hush_engine::Engine;

use crate::cli::Flags;
use crate::report::{self, Case, Fail, Run, Status};

/// Where `hush test` keeps what a failed test leaves behind.
pub(crate) const DEFAULT_RESULTS: &str = "hush-results";

/// The file ending of a test file, for running every test in a folder.
const TEST_ENDING: &str = "hush";

/// The most runs `--repeat` takes: enough to catch a one-in-twenty flake.
const MOST_RUNS: usize = 50;

pub(crate) fn run<P: Platform>(engine: &mut Engine<P>, flags: &Flags) -> Result<String, String> {
    let files = test_files(&flags.positional)?;
    let results = Path::new(flags.value("--out").unwrap_or(DEFAULT_RESULTS));
    let repeat = match flags.value("--repeat") {
        None => 1,
        Some(n) => n
            .parse::<usize>()
            .ok()
            .filter(|n| (1..=MOST_RUNS).contains(n))
            .ok_or_else(|| format!("--repeat needs a count from 1 to {MOST_RUNS}, got '{n}'"))?,
    };
    let started = std::time::Instant::now();
    let mut out = String::new();
    let mut cases = Vec::new();
    for file in &files {
        let name = file
            .file_stem()
            .map_or_else(|| "test".into(), |stem| stem.to_string_lossy().into_owned());
        let shown = file
            .file_name()
            .map_or_else(|| name.clone(), |n| n.to_string_lossy().into_owned());
        let source = std::fs::read_to_string(file)
            .map_err(|e| format!("couldn't read {}: {e}", file.display()))?;
        let mut case = Case {
            name: shown.clone(),
            runs: Vec::new(),
        };
        for index in 0..repeat {
            // Each run's leftovers get their own names when there are several.
            let stem = match repeat {
                1 => name.clone(),
                _ => format!("{name}-run{}", index + 1),
            };
            case.runs.push(run_once(
                engine,
                &source,
                results,
                &stem,
                flags.switch("--record"),
            ));
        }
        out.push_str(&line(&case, results));
        cases.push(case);
    }
    let seconds = started.elapsed().as_secs_f64();
    if flags.switch("--report") {
        std::fs::create_dir_all(results)
            .map_err(|e| format!("couldn't make {}: {e}", results.display()))?;
        for (file, text) in [
            ("junit.xml", report::junit(&cases, seconds)),
            ("report.html", report::html(&cases, seconds)),
        ] {
            let path = results.join(file);
            std::fs::write(&path, text)
                .map_err(|e| format!("couldn't write {}: {e}", path.display()))?;
        }
        out.push_str(&format!(
            "# report: {} · {}\n",
            results.join("junit.xml").display(),
            results.join("report.html").display()
        ));
    }
    let count = |status| {
        cases
            .iter()
            .filter(|c: &&Case| c.status() == status)
            .count()
    };
    let (failed, flaky) = (count(Status::Failed), count(Status::Flaky));
    out.push_str(&format!(
        "# {} test{}{} · {} · {seconds:.2} s\n",
        files.len(),
        if files.len() == 1 { "" } else { "s" },
        match repeat {
            1 => String::new(),
            n => format!(" × {n} runs"),
        },
        match (failed, flaky) {
            (0, 0) => "all passed".to_owned(),
            (failed, 0) => format!("{failed} failed"),
            (0, flaky) => format!("{flaky} flaky"),
            (failed, flaky) => format!("{failed} failed, {flaky} flaky"),
        }
    ));
    if failed + flaky == 0 {
        Ok(out)
    } else {
        Err(out)
    }
}

/// Runs a test once, writing what a failure leaves behind under `stem`.
fn run_once<P: Platform>(
    engine: &mut Engine<P>,
    source: &str,
    results: &Path,
    stem: &str,
    record: bool,
) -> Run {
    let movie = record.then(|| {
        results
            .join(format!("{stem}.mp4"))
            .to_string_lossy()
            .into_owned()
    });
    let started = std::time::Instant::now();
    let test = match engine.test(source, movie.as_deref()) {
        Ok(test) => test,
        Err(error) => {
            return Run {
                seconds: started.elapsed().as_secs_f64(),
                failure: Some(Fail {
                    line: 0,
                    text: String::new(),
                    reason: error.to_string(),
                    outline: None,
                    files: Vec::new(),
                }),
            };
        }
    };
    let seconds = test.elapsed.as_secs_f64();
    let Some(failure) = test.failure else {
        return Run {
            seconds,
            failure: None,
        };
    };
    let _ = std::fs::create_dir_all(results);
    let mut files = Vec::new();
    let mut keep = |file: String, bytes: &[u8]| {
        if std::fs::write(results.join(&file), bytes).is_ok() {
            files.push(file);
        }
    };
    if let Some(outline) = &failure.outline {
        keep(format!("{stem}.txt"), outline.as_bytes());
    }
    if let Some(picture) = &failure.picture {
        keep(format!("{stem}.jpg"), &picture.jpeg);
    }
    // Listed only when it was written; otherwise the reason goes with the
    // failure, so the report doesn't link a movie that isn't there.
    let mut reason = failure.reason;
    if let Some(movie) = &failure.movie {
        let file = format!("{stem}.mp4");
        if results.join(&file).exists() {
            files.push(file);
        } else {
            reason = format!("{reason} ({movie})");
        }
    }
    Run {
        seconds,
        failure: Some(Fail {
            line: failure.line,
            text: failure.text,
            reason,
            outline: failure.outline,
            files,
        }),
    }
}

/// The lines `hush test` prints for one test file.
fn line(case: &Case, results: &Path) -> String {
    let seconds: f64 = case.runs.iter().map(|run| run.seconds).sum();
    let runs = case.runs.len();
    let first = case.runs.iter().find_map(|run| run.failure.as_ref());
    match (case.status(), first) {
        (Status::Passed, _) | (_, None) => match runs {
            1 => format!("ok   {} · {seconds:.2} s\n", case.name),
            n => format!("ok   {} · {n}/{n} runs · {seconds:.2} s\n", case.name),
        },
        (status, Some(fail)) => {
            let word = if status == Status::Flaky {
                "FLAKY"
            } else {
                "FAIL "
            };
            let runs = match runs {
                1 => String::new(),
                n => format!(" · passed {}/{n} runs", n - case.failed()),
            };
            let at = match fail.line {
                0 => String::new(),
                line => format!(":{line} `{}`", fail.text),
            };
            let mut out = format!(
                "{word} {}{at} · {seconds:.2} s{runs}\n     {}\n",
                case.name, fail.reason
            );
            if !fail.files.is_empty() {
                let paths: Vec<String> = fail
                    .files
                    .iter()
                    .map(|file| results.join(file).display().to_string())
                    .collect();
                out.push_str(&format!("     {}\n", paths.join(" · ")));
            }
            out
        }
    }
}

/// The test files named, with folders replaced by the `.hush` files in
/// them, in name order.
fn test_files(named: &[String]) -> Result<Vec<PathBuf>, String> {
    if named.is_empty() {
        return Err("test needs FILE or FOLDER; run hush --help".into());
    }
    let mut files = Vec::new();
    for path in named.iter().map(Path::new) {
        if !path.is_dir() {
            files.push(path.to_path_buf());
            continue;
        }
        let mut found: Vec<_> = std::fs::read_dir(path)
            .map_err(|e| format!("couldn't read {}: {e}", path.display()))?
            .filter_map(|entry| entry.ok().map(|entry| entry.path()))
            .filter(|file| file.extension().is_some_and(|ending| ending == TEST_ENDING))
            .collect();
        if found.is_empty() {
            return Err(format!("{} has no .{TEST_ENDING} files", path.display()));
        }
        found.sort();
        files.extend(found);
    }
    Ok(files)
}
