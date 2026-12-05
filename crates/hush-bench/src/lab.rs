//! The lab app (bench/lab/HushLab.swift): built, launched in the
//! background, read through its log, and quit.

use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Duration, Instant};

use serde_json::Value;

pub(crate) struct Lab {
    binary: PathBuf,
    log: PathBuf,
}

impl Lab {
    /// Builds the lab into `dir` as an app bundle and opens it behind the
    /// user's apps, through LaunchServices like an agent would. Waits for
    /// it to say it's ready.
    pub(crate) fn launch(dir: &Path) -> Result<Lab, String> {
        let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../bench/lab/HushLab.swift");
        let contents = dir.join("HushLab.app/Contents");
        std::fs::create_dir_all(contents.join("MacOS")).map_err(|e| e.to_string())?;
        std::fs::write(
            contents.join("Info.plist"),
            r#"<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>dev.hush.lab</string>
<key>CFBundleName</key><string>HushLab</string>
<key>CFBundleExecutable</key><string>HushLab</string>
<key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>"#,
        )
        .map_err(|e| e.to_string())?;
        let binary = contents.join("MacOS/HushLab");
        let built = Command::new("swiftc")
            .args(["-O", "-o"])
            .arg(&binary)
            .arg(&source)
            .status()
            .map_err(|e| {
                format!("swiftc didn't run ({e}); install the Xcode command line tools")
            })?;
        if !built.success() {
            return Err("the lab didn't build".into());
        }
        // A lab an interrupted run left behind would answer to the same
        // name and windows; only this run's may be measured.
        let _ = Command::new("/usr/bin/pkill")
            .arg("-x")
            .arg("HushLab")
            .status();
        let log = dir.join("lab.log");
        let _ = std::fs::remove_file(&log);
        let opened = Command::new("/usr/bin/open")
            .args(["-g", "-n", "-a"])
            .arg(dir.join("HushLab.app"))
            .arg("--args")
            .arg(&log)
            .status()
            .map_err(|e| e.to_string())?;
        if !opened.success() {
            return Err("the lab didn't open".into());
        }
        let lab = Lab { binary, log };
        lab.wait_for(Duration::from_secs(10), 0, |e| e["e"] == "ready")
            .ok_or("the lab never said it was ready")?;
        Ok(lab)
    }

    /// Every log line so far, parsed.
    pub(crate) fn events(&self) -> Vec<Value> {
        std::fs::read_to_string(&self.log)
            .unwrap_or_default()
            .lines()
            .filter_map(|line| serde_json::from_str(line).ok())
            .collect()
    }

    /// How many lines the log has, to look only at what comes after.
    pub(crate) fn mark(&self) -> usize {
        self.events().len()
    }

    /// The first event after line `since` that `wanted` picks, waiting up
    /// to `limit` for it. Polls the log file: the lab writes it, and
    /// reading it every few ms costs the bench nothing it measures.
    pub(crate) fn wait_for(
        &self,
        limit: Duration,
        since: usize,
        wanted: impl Fn(&Value) -> bool,
    ) -> Option<Value> {
        let deadline = Instant::now() + limit;
        loop {
            if let Some(found) = self.events().into_iter().skip(since).find(&wanted) {
                return Some(found);
            }
            if Instant::now() >= deadline {
                return None;
            }
            std::thread::sleep(Duration::from_millis(5));
        }
    }

    /// Times anything disturbed the user: the lab became the front app or
    /// was activated, or the clipboard changed.
    pub(crate) fn disturbances(&self) -> serde_json::Value {
        let events = self.events();
        let count = |name: &str| events.iter().filter(|e| e["e"] == name).count();
        serde_json::json!({
            "activated": count("ACTIVATED"),
            "front_samples": count("FRONT"),
            "clipboard": count("CLIPBOARD"),
        })
    }
}

impl Drop for Lab {
    fn drop(&mut self) {
        let _ = Command::new("/usr/bin/pkill")
            .arg("-f")
            .arg(&self.binary)
            .status();
    }
}

/// Milliseconds on CLOCK_UPTIME_RAW, the lab's clock.
pub(crate) fn uptime() -> f64 {
    // SAFETY: reading a clock has no preconditions.
    (unsafe { clock_gettime_nsec_np(CLOCK_UPTIME_RAW) }) as f64 / 1e6
}

const CLOCK_UPTIME_RAW: u32 = 8;

unsafe extern "C" {
    fn clock_gettime_nsec_np(clock: u32) -> u64;
}
