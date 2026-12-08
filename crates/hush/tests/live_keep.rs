//! `keep` across two real apps: a value read in the fixture names the
//! Calculator button to press, by `{name}` in a locator. (Calculator ignores
//! typed text sent in the background; it takes keys and clicks.)
//!
//! cargo test -p hush --release --test live_keep -- --ignored --nocapture

#![cfg(target_os = "macos")]

use std::time::{Duration, Instant};

use hush_engine::{Engine, ObserveOptions};
use hush_macos::MacPlatform;

mod common;

use common::{front, launch, reference};

#[test]
#[ignore = "opens the fixture and Calculator in the background and acts on them; needs the owner's go-ahead"]
fn a_kept_value_crosses_apps_without_the_clipboard() {
    let mut engine = Engine::new(MacPlatform::new().expect("Accessibility permission"));
    let user_app = front(&engine);
    let clipboard = pasteboard();
    let fixture = launch(true);
    // A fresh fixture can take seconds to answer on a busy Mac.
    let deadline = Instant::now() + Duration::from_secs(15);
    let outline = loop {
        match engine.observe("HushFixture", ObserveOptions::default()) {
            Ok(outline) => break outline,
            Err(_) if Instant::now() < deadline => std::thread::sleep(Duration::from_millis(100)),
            Err(error) => panic!("the fixture never showed up ({error})"),
        }
    };
    let field = reference(&outline, "field");
    let report = engine
        .act(
            "HushFixture",
            None,
            &[format!("set {field} \"7\""), format!("keep digit {field}")],
        )
        .unwrap();
    assert!(report.contains("# kept digit (1 chars)"), "{report}");

    // Started in the background by observe, as an agent would, and quit
    // again even when an assert fails, unless the user had it open.
    let _calculator = (!running("Calculator")).then_some(Quit("Calculator"));
    let first = engine
        .observe("Calculator", ObserveOptions::default())
        .unwrap();
    println!("{first}");
    let report = engine
        .act(
            "Calculator",
            None,
            &["key escape".into(), "click button \"{digit}\"".into()],
        )
        .unwrap();
    println!("{report}");
    assert!(!report.contains("stopped"), "{report}");
    let shown = engine
        .observe(
            "Calculator",
            ObserveOptions {
                full: true,
                ..ObserveOptions::default()
            },
        )
        .unwrap();
    assert!(
        shown.contains("text \"7\""),
        "Calculator shows the kept digit:\n{shown}"
    );
    assert_eq!(
        front(&engine),
        user_app,
        "the user's front app never changed"
    );
    assert_eq!(pasteboard(), clipboard, "the clipboard was never touched");
    drop(fixture);
}

/// Quits the app when dropped.
struct Quit(&'static str);

impl Drop for Quit {
    fn drop(&mut self) {
        let _ = std::process::Command::new("/usr/bin/osascript")
            .args(["-e", &format!("tell application \"{}\" to quit", self.0)])
            .status();
    }
}

fn running(name: &str) -> bool {
    std::process::Command::new("/usr/bin/pgrep")
        .args(["-x", name])
        .status()
        .is_ok_and(|s| s.success())
}

/// What the clipboard holds, read without changing it.
fn pasteboard() -> Vec<u8> {
    std::process::Command::new("/usr/bin/pbpaste")
        .output()
        .map(|out| out.stdout)
        .unwrap_or_default()
}
