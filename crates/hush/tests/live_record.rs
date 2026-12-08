//! A captioned recording of the fixture: the movie is written and its
//! frames show each step along the bottom.
//!
//! HUSH_MOVIE=/path/to/out.mp4 cargo test -p hush --release --test live_record -- --ignored --nocapture

#![cfg(target_os = "macos")]

use std::time::{Duration, Instant};

use hush_engine::{Engine, ObserveOptions};
use hush_macos::MacPlatform;

mod common;

use common::{launch, reference};

#[test]
#[ignore = "opens a fixture window behind the user's apps and records it; needs the owner's go-ahead"]
fn a_captioned_recording_is_written() {
    let mut engine = Engine::new(MacPlatform::new().expect("Accessibility permission"));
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
    let out = std::env::var("HUSH_MOVIE").unwrap_or_else(|_| {
        std::env::temp_dir()
            .join("hush-captions.mp4")
            .to_string_lossy()
            .into_owned()
    });
    engine.record_start("HushFixture", None).unwrap();
    let steps = [
        format!("click {}", reference(&outline, "button \"Increment\"")),
        format!("type {} \"Ada Lovelace\"", reference(&outline, "field")),
        format!("click {}", reference(&outline, "checkbox")),
    ];
    for step in &steps {
        let report = engine
            .act("HushFixture", None, std::slice::from_ref(step))
            .unwrap();
        assert!(!report.contains("stopped"), "{report}");
        // Spaces the steps out so each caption is on screen a while.
        std::thread::sleep(Duration::from_millis(700));
    }
    let written = engine
        .record_stop(Some("Claude"), Some(&out), true)
        .unwrap();
    println!("{written}");
    assert!(written.starts_with("wrote "), "{written}");
    assert!(
        std::fs::metadata(&out).unwrap().len() > 10_000,
        "a real movie"
    );
    let log = std::fs::read_to_string(&fixture.log).unwrap_or_default();
    assert!(
        !log.contains("ACTIVATED"),
        "the fixture was activated:\n{log}"
    );
}
