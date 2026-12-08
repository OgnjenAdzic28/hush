//! `wait change` on a real app: one engine waits while another, as a second
//! agent or the app's own work would, changes the fixture's window.
//!
//! cargo test -p hush --release --test live_watch -- --ignored --nocapture

#![cfg(target_os = "macos")]

use std::time::{Duration, Instant};

use hush_engine::{Engine, ObserveOptions};
use hush_macos::MacPlatform;

mod common;

use common::{front, launch, reference};

#[test]
#[ignore = "opens a fixture window behind the user's apps and acts on it; needs the owner's go-ahead"]
fn wait_change_wakes_on_the_change_and_reports_it() {
    let mut waiter = Engine::new(MacPlatform::new().expect("Accessibility permission"));
    let user_app = front(&waiter);
    let fixture = launch(true);
    // A fresh fixture can take seconds to answer on a busy Mac.
    let deadline = Instant::now() + Duration::from_secs(15);
    let outline = loop {
        match waiter.observe("HushFixture", ObserveOptions::default()) {
            Ok(outline) => break outline,
            Err(_) if Instant::now() < deadline => std::thread::sleep(Duration::from_millis(100)),
            Err(error) => panic!("the fixture never showed up ({error})"),
        }
    };
    let increment = format!("click {}", reference(&outline, "button \"Increment\""));
    let clicker = std::thread::spawn(move || {
        let mut other = Engine::new(MacPlatform::new().unwrap());
        // Gives the waiter time to start waiting.
        std::thread::sleep(Duration::from_millis(500));
        let clicked = Instant::now();
        let report = other.act("HushFixture", None, &[increment]).unwrap();
        assert!(!report.contains("stopped"), "{report}");
        clicked
    });
    let report = waiter
        .act("HushFixture", None, &["wait change within 10s".into()])
        .unwrap();
    let woke = Instant::now();
    let clicked = clicker.join().unwrap();
    println!("{report}\n(woke {:?} after the click)", woke - clicked);
    assert!(report.starts_with("# 1/1 steps"), "{report}");
    assert!(report.contains("~ "), "it reports what changed: {report}");
    assert!(
        woke - clicked < Duration::from_secs(1),
        "it wakes on the change, not the deadline"
    );
    assert_eq!(
        front(&waiter),
        user_app,
        "the user's front app never changed"
    );
    let log = std::fs::read_to_string(&fixture.log).unwrap_or_default();
    assert!(
        !log.contains("ACTIVATED"),
        "the fixture was activated:\n{log}"
    );
}

#[test]
#[ignore = "opens a fixture window behind the user's apps and acts on it; needs the owner's go-ahead"]
fn a_second_agent_is_told_the_window_is_taken() {
    let leases = std::sync::Arc::new(hush_engine::Leases::default());
    let mut first = Engine::new(MacPlatform::new().expect("Accessibility permission"));
    first.share_windows(leases.holder("Codex"));
    let mut second = Engine::new(MacPlatform::new().unwrap());
    second.share_windows(leases.holder("Claude Code"));
    let fixture = launch(true);
    // A fresh fixture can take seconds to answer on a busy Mac.
    let deadline = Instant::now() + Duration::from_secs(15);
    let outline = loop {
        match first.observe("HushFixture", ObserveOptions::default()) {
            Ok(outline) => break outline,
            Err(_) if Instant::now() < deadline => std::thread::sleep(Duration::from_millis(100)),
            Err(error) => panic!("the fixture never showed up ({error})"),
        }
    };
    let increment = format!("click {}", reference(&outline, "button \"Increment\""));
    let report = first
        .act("HushFixture", None, std::slice::from_ref(&increment))
        .unwrap();
    assert!(!report.contains("stopped"), "{report}");
    // Reading stays open; acting is refused while Codex holds the window.
    second
        .observe("HushFixture", ObserveOptions::default())
        .unwrap();
    let refused = second
        .act("HushFixture", None, std::slice::from_ref(&increment))
        .unwrap_err()
        .to_string();
    println!("{refused}");
    assert!(
        refused.contains("Codex is acting on this HushFixture window"),
        "{refused}"
    );
    // As the refusal says: a window of its own, through the menu bar.
    let opened = second
        .act("HushFixture", None, &["menu Test > New Window".into()])
        .unwrap();
    println!("{opened}");
    let title = opened
        .split("act on it with window \"")
        .nth(1)
        .and_then(|rest| rest.split('"').next())
        .unwrap_or_else(|| panic!("it opened a window: {opened}"))
        .to_owned();
    let own = second
        .observe(
            "HushFixture",
            ObserveOptions {
                window: Some(&title),
                ..ObserveOptions::default()
            },
        )
        .unwrap();
    println!("{own}");
    // Its new window is now the app's main one; Codex keeps to its own.
    let report = first
        .act("HushFixture", None, std::slice::from_ref(&increment))
        .unwrap();
    assert!(
        !report.contains("stopped"),
        "Codex still acts on its window: {report}"
    );
    drop(first);
    let report = second.act("HushFixture", None, &[increment]).unwrap();
    assert!(
        !report.contains("stopped"),
        "once Codex ends, it's free: {report}"
    );
    let log = std::fs::read_to_string(&fixture.log).unwrap_or_default();
    assert!(
        !log.contains("ACTIVATED"),
        "the fixture was activated:\n{log}"
    );
}

#[test]
#[ignore = "moves a fixture window to the lane and back, and acts on it; needs the owner's go-ahead"]
fn ask_gives_the_window_back_and_waits_until_the_user_is_done() {
    let mut agent = Engine::new(MacPlatform::new().expect("Accessibility permission"));
    let user_app = front(&agent);
    let fixture = launch(true);
    // A fresh fixture can take seconds to answer on a busy Mac.
    let deadline = Instant::now() + Duration::from_secs(15);
    let outline = loop {
        match agent.observe("HushFixture", ObserveOptions::default()) {
            Ok(outline) => break outline,
            Err(_) if Instant::now() < deadline => std::thread::sleep(Duration::from_millis(100)),
            Err(error) => panic!("the fixture never showed up ({error})"),
        }
    };
    let report = agent
        .act("HushFixture", Some("Hush Fixture"), &["lane".into()])
        .unwrap();
    assert!(!report.contains("stopped"), "{report}");
    let increment = format!("click {}", reference(&outline, "button \"Increment\""));
    // Stands in for the user finishing their part.
    let user = std::thread::spawn(move || {
        let mut other = Engine::new(MacPlatform::new().unwrap());
        std::thread::sleep(Duration::from_millis(800));
        other
            .act("HushFixture", Some("Hush Fixture"), &[increment])
            .unwrap()
    });
    let report = agent
        .act(
            "HushFixture",
            Some("Hush Fixture"),
            &["ask until text \"Count 1\" within 10s".into()],
        )
        .unwrap();
    let _ = user.join();
    println!("{report}");
    assert!(report.contains("the user was done after"), "{report}");
    assert!(
        report.contains("Count 1"),
        "it reports what they did: {report}"
    );
    assert_eq!(
        front(&agent),
        user_app,
        "Hush never brought the app forward"
    );
    let log = std::fs::read_to_string(&fixture.log).unwrap_or_default();
    assert!(
        !log.contains("ACTIVATED"),
        "the fixture was activated:\n{log}"
    );
}
