#![cfg(target_os = "macos")]

use std::fs;
use std::path::PathBuf;
use std::process::{Child, Command};
use std::time::{Duration, Instant};

struct Fixture(Child, PathBuf);
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
        let _ = fs::remove_dir_all(&self.1);
    }
}

#[test]
#[ignore = "opens a disposable AppKit window behind the desktop"]
fn moves_reach_only_the_opted_in_area() {
    let root =
        PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join(format!("hover-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..");
    let contents = root.join("HoverFixture.app/Contents");
    fs::create_dir_all(contents.join("MacOS")).unwrap();
    fs::write(
        contents.join("Info.plist"),
        r#"<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>dev.hush.hover-fixture</string>
<key>CFBundleName</key><string>HoverFixture</string>
<key>CFBundleExecutable</key><string>HoverFixture</string>
<key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>"#,
    )
    .unwrap();
    let binary = contents.join("MacOS/HoverFixture");
    let state = root.join("state");
    assert!(
        Command::new(repo.join("scripts/quiet"))
            .arg("swiftc")
            .arg(repo.join("integrations/appkit/HushHover.swift"))
            .arg(repo.join("crates/hush/tests/HoverFixture.swift"))
            .arg("-o")
            .arg(&binary)
            .status()
            .unwrap()
            .success()
    );
    let child = Command::new(binary).arg(&state).spawn().unwrap();
    let fixture = Fixture(child, root);
    let expect = |wanted: &str| {
        let deadline = Instant::now() + Duration::from_secs(4);
        loop {
            let actual = fs::read_to_string(&state).unwrap_or_default();
            if actual == wanted {
                return;
            }
            assert!(Instant::now() < deadline, "expected {wanted}, saw {actual}");
            std::thread::sleep(Duration::from_millis(20));
        }
    };
    expect("ready");
    for (step, wanted) in [
        ("hover 80,195", "1 1 0 false false"),
        ("hover 310,195", "2 1 0 false false"),
        ("hover 180,202", "3 2 0 false false"),
    ] {
        let output = Command::new(env!("CARGO_BIN_EXE_hush"))
            .env("HUSH_NO_DAEMON", "1")
            .args(["act", &fixture.0.id().to_string(), step])
            .output()
            .unwrap();
        assert!(output.status.success(), "{output:?}");
        expect(wanted);
    }
}
