//! Drives the Electron fixture (bench/electron) while other windows cover
//! it, and checks from the page's own log that every step reached it.
//!
//! Chromium stops drawing a page whose window is covered, and a page that
//! isn't drawing holds scrolling, Accessibility presses and what keys
//! change. Hush takes such a window to the lane for the step. The fixture
//! opens behind every window and is never activated, so the person using
//! the Mac sees nothing; it needs a window on screen large enough to cover
//! it (any maximized one).
//!
//! scripts/live live_web

#![cfg(target_os = "macos")]

use std::path::Path;
use std::time::{Duration, Instant};

use hush_engine::{Engine, ObserveOptions};
use hush_macos::MacPlatform;

mod common;

use common::{front, launch_web};

fn logged(log: &Path, needle: &str, within: Duration) -> bool {
    let deadline = Instant::now() + within;
    loop {
        if std::fs::read_to_string(log).is_ok_and(|text| text.contains(needle)) {
            return true;
        }
        if Instant::now() >= deadline {
            return false;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
}

#[test]
#[ignore = "opens the Electron fixture behind every window and moves it to the lane; needs the owner's go-ahead"]
fn a_covered_chromium_window_takes_scrolls_presses_and_keys() {
    let mut engine = Engine::new(MacPlatform::new().expect("Accessibility permission"));
    let user_app = front(&engine);
    let web = launch_web();
    assert!(
        logged(&web.log, "shown", Duration::from_secs(20)),
        "the fixture never showed its window"
    );

    // The first read that finds the window already has its page.
    let deadline = Instant::now() + Duration::from_secs(10);
    let outline = loop {
        match engine.observe("HushWeb", ObserveOptions::default()) {
            Ok(outline) => break outline,
            Err(_) if Instant::now() < deadline => std::thread::sleep(Duration::from_millis(50)),
            Err(error) => panic!("the fixture never became reachable: {error:?}"),
        }
    };
    assert!(
        outline.contains("button \"Increment\""),
        "the first read missed the page:\n{outline}"
    );

    // A page stops drawing when its window goes from shown to covered. The
    // fixture opened covered, so it goes to the lane and back once.
    for step in ["lane", "unlane"] {
        let report = engine.act("HushWeb", None, &[step.to_owned()]).unwrap();
        assert!(!report.contains("stopped"), "{step} failed: {report}");
    }
    assert!(
        logged(&web.log, " hidden ", Duration::from_secs(5)),
        "the fixture's page kept drawing: nothing on this screen covers its window \
         (240,160, 700x520). Open a maximized window and run again"
    );

    let steps = [
        "scroll list \"Rows\" down 5".to_owned(),
        "click button \"Increment\"".to_owned(),
        "focus list \"Rows\"".to_owned(),
        "key pagedown".to_owned(),
    ];
    let report = engine.act("HushWeb", None, &steps).expect("act runs");
    println!("{report}");
    assert!(!report.contains("stopped"), "a step failed: {report}");
    for expected in ["wheel dy 200", "increment 1", "key PageDown in list"] {
        assert!(
            logged(&web.log, expected, Duration::from_secs(2)),
            "missing \"{expected}\" in the fixture log:\n{}",
            std::fs::read_to_string(&web.log).unwrap_or_default()
        );
    }
    // The wheel moved the list, and so did the key: 5 lines, then a page.
    assert!(
        logged(&web.log, "list scrolled to 480", Duration::from_secs(2)),
        "the list didn't scroll:\n{}",
        std::fs::read_to_string(&web.log).unwrap_or_default()
    );
    assert_eq!(front(&engine), user_app, "the user's front app changed");
}
