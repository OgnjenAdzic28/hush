//! scripts/live live_chromium_drag
#![cfg(target_os = "macos")]

use std::fs;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

struct Fixture(Child, PathBuf);
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
        let _ = fs::remove_dir_all(&self.1);
    }
}

fn until(mut check: impl FnMut() -> bool) {
    let deadline = Instant::now() + Duration::from_secs(15);
    while !check() {
        assert!(
            Instant::now() < deadline,
            "fixture did not signal readiness"
        );
        std::thread::sleep(Duration::from_millis(30));
    }
}

#[test]
#[ignore = "uses an isolated Electron instance and its own local DevTools socket"]
fn page_sees_left_held_on_every_move() {
    let root =
        PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("drag-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let log = root.join("events");
    let stderr = root.join("stderr");
    let build = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../bench/electron/build.sh");
    let built = Command::new(build).output().unwrap();
    assert!(built.status.success());
    let binary = PathBuf::from(String::from_utf8_lossy(&built.stdout).trim())
        .join("Contents/MacOS/Electron");
    let mut command = Command::new(binary);
    if let Some(back) = hush_macos::back_window() {
        command.arg(format!("--under={back}"));
    }
    let child = command
        .arg("--remote-debugging-port=0")
        .arg(format!("--user-data-dir={}", root.display()))
        .arg("--disable-backgrounding-occluded-windows")
        .arg("--force-renderer-accessibility")
        .arg(format!("--log={}", log.display()))
        .stdout(Stdio::null())
        .stderr(fs::File::create(&stderr).unwrap())
        .spawn()
        .unwrap();
    let fixture = Fixture(child, root.clone());
    let events = || fs::read_to_string(&log).unwrap_or_default();
    until(|| events().contains("shown"));
    let debug = fs::read_to_string(stderr).unwrap();
    let url = debug
        .lines()
        .find_map(|line| line.strip_prefix("DevTools listening on "))
        .expect("DevTools socket");
    let run = || {
        let mut command = Command::new(env!("CARGO_BIN_EXE_hush"));
        command
            .env("TMPDIR", &root)
            .env("HUSH_NO_DAEMON", "1")
            .env("HUSH_CHROMIUM_WS", url);
        let output = command
            .args([
                "act",
                &fixture.0.id().to_string(),
                "drag 100,420 to 300,430",
            ])
            .output()
            .unwrap();
        let response = format!(
            "{}{}",
            String::from_utf8_lossy(&output.stdout),
            String::from_utf8_lossy(&output.stderr)
        );
        assert!(
            output.status.success() && !response.contains("stopped"),
            "{response}"
        );
    };
    run();
    until(|| events().contains("pad up"));
    let text = events();
    let (_, rest) = text.split_once("pad down").expect("press reached the pad");
    let (held, _) = rest.split_once("pad up").unwrap();
    let moves = held
        .lines()
        .filter(|l| l.contains(" buttons "))
        .collect::<Vec<_>>();
    assert!(
        !moves.is_empty() && moves.iter().all(|m| m.contains(" buttons 1 ")),
        "{text}"
    );
    assert_eq!(text.matches("pad down").count(), 1);
    assert_eq!(text.matches("pad up").count(), 1);
    eprintln!("{} moves held on the connected page", moves.len());
}
