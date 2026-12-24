#![cfg(target_os = "macos")]

use std::fs;
use std::os::unix::fs::DirBuilderExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command};
use std::time::{Duration, Instant};

const HUSH: &str = env!("CARGO_BIN_EXE_hush");

struct Desktop {
    root: PathBuf,
    daemon: Option<Child>,
}

impl Drop for Desktop {
    fn drop(&mut self) {
        for folder in fs::read_dir(&self.root).into_iter().flatten().flatten() {
            if folder.path().is_dir() {
                let _ = fs::write(folder.path().join("stop"), "");
            }
        }
        if let Some(host) = self.daemon.as_mut() {
            let _ = host.kill();
            let _ = host.wait();
        }
        // Keep the stop files until each disposable process has quit.
        let deadline = Instant::now() + Duration::from_secs(4);
        while Instant::now() < deadline {
            let running = fs::read_dir(&self.root)
                .into_iter()
                .flatten()
                .flatten()
                .any(|folder| {
                    let Ok(state) = fs::read_to_string(folder.path().join("state")) else {
                        return false;
                    };
                    let Some(pid) = state.split_whitespace().next() else {
                        return false;
                    };
                    Command::new("ps")
                        .args(["-p", pid])
                        .output()
                        .is_ok_and(|p| p.status.success())
                });
            if !running {
                let _ = fs::remove_dir_all(&self.root);
                return;
            }
            std::thread::sleep(Duration::from_millis(30));
        }
    }
}

fn run(command: &mut Command) {
    let output = command.output().unwrap();
    assert!(output.status.success(), "{command:?} {output:?}");
}

fn wait(mut ready: impl FnMut() -> bool) {
    let end = Instant::now() + Duration::from_secs(4);
    while !ready() {
        assert!(Instant::now() < end, "fixture did not become ready");
        std::thread::sleep(Duration::from_millis(20));
    }
}

fn bundle(root: &Path, i: usize) -> PathBuf {
    let name = format!("Pad{i}x{}", std::process::id());
    let app = root.join(&name).join(format!("{name}.app"));
    let contents = app.join("Contents");
    fs::create_dir_all(contents.join("MacOS")).unwrap();
    fs::write(
        contents.join("Info.plist"),
        format!(
            r#"<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>dev.hush.{name}</string>
<key>CFBundleName</key><string>{name}</string>
<key>CFBundleExecutable</key><string>{name}</string>
<key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>"#
        ),
    )
    .unwrap();
    fs::copy(root.join("Pad"), contents.join("MacOS").join(name)).unwrap();
    run(Command::new("codesign")
        .args(["--force", "--sign", "-"])
        .arg(&app));
    app
}

fn client(root: &Path, session: Option<&str>) -> Command {
    let mut c = Command::new(HUSH);
    c.env("TMPDIR", root)
        .env_remove("HUSH_NO_DAEMON")
        .env_remove("HUSH_SESSION");
    match session {
        Some(name) => c.env("HUSH_SESSION", name),
        None => c.env("HUSH_NO_DAEMON", "1"),
    };
    c
}

fn check(root: &Path, app: &Path, session: Option<&str>, expected: &str) {
    let state = app.parent().unwrap().join("state");
    wait(|| state.is_file());
    let initial = fs::read_to_string(&state).unwrap();
    let pid = initial.split_whitespace().next().unwrap();
    for step in ["hover 144,280", "hover 330,280", "hover 191,280"] {
        run(client(root, session).args(["act", pid, step]));
    }
    let observed = fs::read_to_string(&state).unwrap();
    assert_eq!(observed, format!("{pid} {expected}"));
}

#[test]
#[ignore = "launches disposable windows behind the desktop"]
fn overlapping_opens_and_reconnecting_to_running_apps() {
    // Keep the Unix socket path short even in a deep worktree.
    let root = PathBuf::from(format!("/tmp/hush-native-{}", std::process::id()));
    fs::DirBuilder::new().mode(0o700).create(&root).unwrap();
    let mut desktop = Desktop {
        root: root.clone(),
        daemon: None,
    };
    let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    run(Command::new(repo.join("scripts/quiet"))
        .arg("swiftc")
        .arg(repo.join("crates/hush/tests/NativeHover.swift"))
        .arg("-o")
        .arg(root.join("Pad")));
    let [a, b, existing] = [0, 1, 2].map(|i| bundle(&root, i));
    run(client(&root, None).arg("open").arg(&existing));
    desktop.daemon = Some(
        Command::new(HUSH)
            .env("TMPDIR", &root)
            .env_remove("HUSH_SESSION")
            .env_remove("HUSH_NO_DAEMON")
            .arg("daemon")
            .spawn()
            .unwrap(),
    );
    wait(|| root.join("hush.sock").exists());
    check(&root, &existing, Some("existing"), "3 false [144, 191]");
    let slow = bundle(&root, 4);
    fs::write(slow.parent().unwrap().join("slow-order"), "").unwrap();
    run(client(&root, Some("slow")).arg("open").arg(&slow));
    check(&root, &slow, Some("slow"), "3 false [144, 191]");
    // The app without a window keeps polling for ten seconds. It must
    // leave enough time for both other clients to open their windows.
    let idle = bundle(&root, 3);
    let folder = idle.parent().unwrap();
    fs::write(folder.join("windowless"), "").unwrap();
    std::thread::scope(|s| {
        s.spawn(|| run(client(&root, None).arg("open").arg(&idle)));
        wait(|| folder.join("state").exists());
        let started = Instant::now();
        std::thread::scope(|s| {
            s.spawn(|| run(client(&root, Some("a")).arg("open").arg(&a)));
            s.spawn(|| run(client(&root, Some("b")).arg("open").arg(&b)));
        });
        let elapsed = started.elapsed();
        eprintln!("concurrent opens took {elapsed:?}");
        assert!(
            elapsed < Duration::from_secs(8),
            "concurrent opens took {elapsed:?}"
        );
    });
    for app in [&a, &b] {
        check(&root, app, Some("another"), "3 false [144, 191]");
        check(&root, app, None, "6 false [144, 191, 144, 191]");
    }
}

#[test]
#[ignore = "launches a disposable AppKit app before Hush"]
fn already_open_control_reveals_ui_without_moving_or_pressing() {
    let root = PathBuf::from(format!("/tmp/hush-alternate-{}", std::process::id()));
    fs::DirBuilder::new().mode(0o700).create(&root).unwrap();
    let _desktop = Desktop {
        root: root.clone(),
        daemon: None,
    };
    let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    run(Command::new(repo.join("scripts/quiet"))
        .arg("swiftc")
        .arg(repo.join("crates/hush/tests/AlternateHover.swift"))
        .arg("-o")
        .arg(root.join("Pad")));
    for (i, step) in [(4, "hover 144,280"), (5, r#"hover button "Details""#)] {
        let app = bundle(&root, i);
        run(Command::new(root.join("Pad")).arg(&app));
        let state = app.parent().unwrap().join("state");
        wait(|| state.is_file());
        let initial = fs::read_to_string(&state).unwrap();
        let pid = initial.split_whitespace().next().unwrap();
        assert_eq!(initial, format!("{pid} 0 false false"));
        // A second hover over the same control must leave it open without
        // triggering the action a second time.
        for _ in 0..2 {
            let output = client(&root, None)
                .args(["act", pid, step])
                .output()
                .unwrap();
            let report = String::from_utf8_lossy(&output.stdout);
            assert!(
                output.status.success() && report.contains("hover UI visible"),
                "{output:?}"
            );
            wait(|| fs::read_to_string(&state).unwrap() == format!("{pid} 1 true false"));
        }
    }
}
