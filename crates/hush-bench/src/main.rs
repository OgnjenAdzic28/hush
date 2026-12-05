//! Hush Bench: measures background computer use against an app that knows
//! the truth (bench/lab). No model is involved: it measures the tool layer,
//! the part every agent's speed and reliability sits on.
//!
//! cargo run -p hush-bench --release -- [--runs N] [--out DIR]
//!
//! The lab opens behind the user's apps and moves to Hush's lane, so nothing
//! appears on their screen. It needs Accessibility and Screen Recording.

#[cfg(target_os = "macos")]
mod lab;
#[cfg(target_os = "macos")]
mod report;
#[cfg(target_os = "macos")]
mod settle;
#[cfg(target_os = "macos")]
mod stats;
#[cfg(target_os = "macos")]
mod suites;

#[cfg(not(target_os = "macos"))]
fn main() {
    eprintln!("hush-bench runs on macOS for now");
    std::process::exit(1);
}

#[cfg(target_os = "macos")]
fn main() {
    if let Err(message) = run() {
        eprintln!("hush-bench: {message}");
        std::process::exit(1);
    }
}

#[cfg(target_os = "macos")]
fn run() -> Result<(), String> {
    use std::sync::Arc;

    use hush_engine::Engine;
    use hush_macos::MacPlatform;
    use serde_json::json;

    let args: Vec<String> = std::env::args().skip(1).collect();
    let value = |name: &str| {
        args.iter()
            .position(|a| a == name)
            .and_then(|i| args.get(i + 1))
            .cloned()
    };
    let runs: usize = value("--runs").and_then(|n| n.parse().ok()).unwrap_or(20);
    // Absolute: the lab, started by LaunchServices, runs from `/`.
    let out = std::path::absolute(value("--out").unwrap_or_else(|| "hush-bench-results".into()))
        .map_err(|e| e.to_string())?;
    std::fs::create_dir_all(&out).map_err(|e| e.to_string())?;

    // The lane display goes away with the `hush` binary's helper when the
    // bench's lane empties; without one beside this binary, at exit.
    if let Some(hush) = std::env::current_exe()
        .ok()
        .and_then(|exe| Some(exe.parent()?.join("hush")))
        .filter(|hush| hush.exists())
    {
        hush_macos::use_lane_program(hush);
    }
    let platform = Arc::new(MacPlatform::new().map_err(|e| e.to_string())?);
    let lab = lab::Lab::launch(&out)?;
    let mut engine = Engine::new(Arc::clone(&platform));
    for window in ["Hush Lab", "Lab Big"] {
        let report = engine
            .act("HushLab", Some(window), &["lane".into()])
            .map_err(|e| e.to_string())?;
        if report.contains("stopped") {
            return Err(format!("couldn't move {window} to the lane: {report}"));
        }
    }
    let started = std::time::Instant::now();
    eprintln!("settle ({runs} runs per reaction)…");
    let settle = settle::run(&mut engine, &lab, runs);
    eprintln!("refs…");
    let refs = suites::refs(&mut engine, &lab);
    eprintln!("typing…");
    let typing = suites::typing(&mut engine, &lab);
    eprintln!("size…");
    let size = suites::size(Arc::clone(&platform));
    eprintln!("timing…");
    let rhythm = suites::rhythm(&mut engine, &lab);
    eprintln!("sessions…");
    let parallel = suites::parallel(Arc::clone(&platform), 4, 25);
    for window in ["Hush Lab", "Lab Big"] {
        let _ = engine.act("HushLab", Some(window), &["unlane".into()]);
    }
    let results = json!({
        "bench": "hush-bench 1",
        "hush": env!("CARGO_PKG_VERSION"),
        "macos": macos_version(),
        "runs": runs,
        "seconds": (started.elapsed().as_secs_f64() * 10.0).round() / 10.0,
        "settle": settle,
        "refs": refs,
        "typing": typing,
        "size": size,
        "timing": rhythm,
        "sessions": parallel,
        "disturbances": lab.disturbances(),
    });
    let json_path = out.join("results.json");
    let html_path = out.join("report.html");
    std::fs::write(
        &json_path,
        serde_json::to_string_pretty(&results).unwrap_or_default(),
    )
    .map_err(|e| e.to_string())?;
    std::fs::write(&html_path, report::html(&results)).map_err(|e| e.to_string())?;
    print!("{}", report::text(&results));
    println!("{} · {}", json_path.display(), html_path.display());
    Ok(())
}

#[cfg(target_os = "macos")]
fn macos_version() -> String {
    std::process::Command::new("/usr/bin/sw_vers")
        .arg("-productVersion")
        .output()
        .map(|out| String::from_utf8_lossy(&out.stdout).trim().to_owned())
        .unwrap_or_default()
}
