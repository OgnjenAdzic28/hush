//! The fixture app (bench/fixture) and helpers shared by the live tests.

#![allow(dead_code)]

use std::path::PathBuf;
use std::process::Command;

use hush_core::Platform;
use hush_engine::Engine;
use hush_macos::MacPlatform;

pub struct Fixture {
    pub binary: PathBuf,
    pub log: PathBuf,
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = Command::new("/usr/bin/pkill")
            .arg("-f")
            .arg(&self.binary)
            .status();
    }
}

pub fn launch(visible: bool) -> Fixture {
    start(visible, false)
}

/// The fixture as if the user opened it: a lane tool such as Doorman tells
/// agent-launched apps by the agent's environment, and without it leaves
/// the fixture alone, the way it leaves the user's own apps.
pub fn launch_as_user() -> Fixture {
    start(false, true)
}

fn start(visible: bool, as_user: bool) -> Fixture {
    // As the `hush` binary does, so an empty lane's display is removed.
    hush_macos::use_lane_program(env!("CARGO_BIN_EXE_hush").into());
    let dir = PathBuf::from(env!("CARGO_TARGET_TMPDIR"));
    let source =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../bench/fixture/HushFixture.swift");
    // Named by its source, because worktrees share one target directory:
    // each runs the fixture its own source builds, built once.
    let code = std::fs::read(&source).expect("fixture source");
    let mut hasher = std::hash::DefaultHasher::new();
    std::hash::Hash::hash(&code, &mut hasher);
    // The folder, not the bundle: macOS names an app after its bundle.
    let bundle = dir
        .join(format!(
            "fixture-{:016x}",
            std::hash::Hasher::finish(&hasher)
        ))
        .join("HushFixture.app");
    // A real bundle, so it is found the way any app is.
    let contents = bundle.join("Contents");
    std::fs::create_dir_all(contents.join("MacOS")).expect("bundle folders");
    std::fs::write(
        contents.join("Info.plist"),
        r#"<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>dev.hush.fixture</string>
<key>CFBundleName</key><string>HushFixture</string>
<key>CFBundleExecutable</key><string>HushFixture</string>
<key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>"#,
    )
    .expect("Info.plist");
    let binary = contents.join("MacOS/HushFixture");
    // Built only once per source: macOS scans every new unsigned binary
    // before its first launch, which on a busy Mac took longer than a test
    // waits for the fixture's window.
    if !binary.exists() {
        let built = Command::new("swiftc")
            .args(["-O", "-o"])
            .arg(&binary)
            .arg(&source)
            .status()
            .expect("swiftc runs");
        assert!(built.success(), "the fixture builds");
    }
    let log = dir.join("fixture.log");
    let _ = std::fs::remove_file(&log);
    // Through LaunchServices in the background, the way agents open apps. A
    // child process started directly may activate itself at launch.
    let mut open = Command::new("/usr/bin/open");
    if as_user {
        open.env_clear();
        if let Some(home) = std::env::var_os("HOME") {
            open.env("HOME", home);
        }
    }
    let opened = open
        .args(["-g", "-n"])
        .args(if visible {
            &["--env", "FIXTURE_VISIBLE=1"][..]
        } else {
            &[][..]
        })
        .arg("-a")
        .arg(&bundle)
        .arg("--args")
        .arg(&log)
        .status()
        .expect("open runs");
    assert!(opened.success(), "the fixture opens");
    Fixture { binary, log }
}

/// The Electron fixture (bench/electron), opened behind every window on
/// screen and never activated. Its log says what reached its page.
pub fn launch_web() -> Fixture {
    hush_macos::use_lane_program(env!("CARGO_BIN_EXE_hush").into());
    let build = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../bench/electron/build.sh");
    let built = Command::new(&build).output().expect("build.sh runs");
    assert!(built.status.success(), "the Electron fixture builds");
    let bundle = PathBuf::from(String::from_utf8_lossy(&built.stdout).trim());
    let binary = bundle.join("Contents/MacOS/Electron");
    let _ = Command::new("/usr/bin/pkill")
        .arg("-f")
        .arg(&binary)
        .status();
    let log = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("web-fixture.log");
    let _ = std::fs::remove_file(&log);
    let mut open = Command::new("/usr/bin/open");
    open.args(["-g", "-n", "-a"])
        .arg(&bundle)
        .arg("--args")
        .arg(format!("--log={}", log.display()));
    if let Some(back) = hush_macos::back_window() {
        open.arg(format!("--under={back}"));
    }
    assert!(
        open.status().expect("open runs").success(),
        "the fixture opens"
    );
    Fixture { binary, log }
}

/// The ref on the first outline line containing `needle`.
pub fn reference(outline: &str, needle: &str) -> String {
    outline
        .lines()
        .find(|line| line.contains(needle))
        .and_then(|line| line.split_whitespace().next())
        .unwrap_or_else(|| panic!("no line with {needle} in\n{outline}"))
        .to_owned()
}

pub fn front(engine: &Engine<MacPlatform>) -> Option<String> {
    engine
        .platform()
        .apps(None)
        .ok()?
        .into_iter()
        .find(|a| a.frontmost)
        .map(|a| a.name)
}
