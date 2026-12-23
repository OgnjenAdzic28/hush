#![cfg(target_os = "macos")]
// Launch the fixture directly with the shipping switch policy so the lane
// does not move it away from its original desktop before the test starts.
#[path = "../../hush-macos/src/platform/web.rs"]
mod web;
use std::fs;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

struct Fixture(Child, PathBuf, Option<Child>);
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::write(self.1.join("stop"), "");
        if let Some(cover) = &mut self.2 {
            if !until(8, || matches!(cover.try_wait(), Ok(Some(_)))) {
                let _ = cover.kill();
            }
            let _ = cover.wait();
        }
        let _ = self.0.kill();
        let _ = self.0.wait();
        let _ = fs::remove_dir_all(&self.1);
    }
}
fn until(seconds: u64, mut check: impl FnMut() -> bool) -> bool {
    let deadline = Instant::now() + Duration::from_secs(seconds);
    while !check() {
        if Instant::now() >= deadline {
            return false;
        }
        std::thread::sleep(Duration::from_millis(30));
    }
    true
}

#[test]
#[ignore = "temporarily enters full screen in a disposable app; requires approval"]
fn other_space_draws_in_place() {
    let root =
        PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("spaces-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let log = root.join("events");
    let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    let cover = root.join("Cover");
    assert!(
        Command::new(repo.join("scripts/quiet"))
            .arg("swiftc")
            .arg(repo.join("crates/hush/tests/SpaceFixture.swift"))
            .arg("-o")
            .arg(&cover)
            .status()
            .unwrap()
            .success()
    );
    let built = Command::new(repo.join("bench/electron/build.sh"))
        .output()
        .unwrap();
    assert!(built.status.success());
    let binary = PathBuf::from(String::from_utf8_lossy(&built.stdout).trim())
        .join("Contents/MacOS/Electron");
    let opening = hush_core::Opening {
        args: vec![format!("--user-data-dir={}", root.display())],
        ..Default::default()
    };
    let child = Command::new(binary)
        .args(web::web_switches(&opening))
        .args(&opening.args)
        .arg(format!("--log={}", log.display()))
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .unwrap();
    let mut fixture = Fixture(child, root.clone(), None);
    let events = || fs::read_to_string(&log).unwrap_or_default();
    assert!(until(12, || events().contains("shown")));
    let pid = fixture.0.id().to_string();
    let run = |args: &[&str]| {
        let out = Command::new(env!("CARGO_BIN_EXE_hush"))
            .current_dir(&root)
            .env("HUSH_NO_DAEMON", "1")
            .env("TMPDIR", &root)
            .args(args)
            .output()
            .unwrap();
        assert!(
            out.status.success() && !String::from_utf8_lossy(&out.stdout).contains("# stopped"),
            "{} {}",
            String::from_utf8_lossy(&out.stdout)
                .chars()
                .take(135)
                .collect::<String>(),
            String::from_utf8_lossy(&out.stderr)
                .chars()
                .take(125)
                .collect::<String>()
        );
    };
    run(&["observe", &pid]);

    let mut helper = Command::new(cover);
    helper.arg(&root).arg(&pid);

    fixture.2 = Some(helper.spawn().unwrap());
    assert!(until(10, || root.join("full").exists()), "{}", events());
    run(&[
        "act",
        &pid,
        "click button \"Increment\"",
        "scroll 300,200 down 3",
    ]);
    let ok = until(3, || {
        events().contains("increment 1") && events().contains("list scrolled")
    });
    eprintln!("{}", events());
    assert!(ok, "page stalled");
    assert!(
        !root.join("changed").exists(),
        "the active Space or window changed"
    );
    fs::write(root.join("stop"), "").unwrap();
    assert!(
        until(8, || root.join("returned").exists()),
        "test cover did not exit full screen"
    );
}
