//! Settle: does Hush answer when the app has finished, and how long after?
//!
//! Each lab button sets the status after a known delay, and logs the moment
//! it did. Hush's `act` returns a report; the bench checks whether that
//! report already shows the result (caught) or was early (stale), and how
//! long after the app finished the answer came (over-wait). A tool that
//! sleeps a fixed time is either stale on slow reactions or slow on fast
//! ones; this shows which, per reaction shape.

use std::time::Duration;

use hush_core::Platform;
use hush_engine::Engine;
use serde_json::{Value, json};

use crate::lab::{Lab, uptime};
use crate::stats::spread;

/// The reactions: the lab button, and what it does.
const SHAPES: [(&str, &str); 6] = [
    ("Load 0", "answers at once"),
    ("Load 40", "answers after 40 ms"),
    ("Load 250", "answers after 250 ms, silent until then"),
    ("Load 900", "answers after 900 ms, silent until then"),
    (
        "Two phase",
        "shows 'working' at once, the result 600 ms later",
    ),
    ("Burst", "ten changes 30 ms apart, then the result"),
];

pub(crate) fn run<P: Platform>(engine: &mut Engine<P>, lab: &Lab, runs: usize) -> Value {
    let mut shapes = Vec::new();
    for (button, what) in SHAPES {
        let plain = measure(engine, lab, runs, button, false);
        let waited = measure(engine, lab, runs, button, true);
        shapes.push(json!({
            "button": button,
            "what": what,
            "act": plain,
            "act_then_wait": waited,
        }));
    }
    json!({ "shapes": shapes })
}

/// `runs` presses of `button`, alone or followed by a `wait` for the
/// result, as an agent that knows what it is waiting for would write it.
fn measure<P: Platform>(
    engine: &mut Engine<P>,
    lab: &Lab,
    runs: usize,
    button: &str,
    wait: bool,
) -> Value {
    let (mut caught, mut over_wait, mut stale_by, mut round) = (0, vec![], vec![], vec![]);
    let mut settled = Vec::new();
    for _ in 0..runs {
        let since = lab.mark();
        // The run number the lab will give this press: one past the last.
        let next = lab.events().iter().filter(|e| e["e"] == "done").count() + 1;
        let mut steps = vec![format!("click button \"{button}\"")];
        if wait {
            steps.push(format!("wait text \"done {next}\" within 3s"));
        }
        let started = uptime();
        let report = engine.act("HushLab", Some("Hush Lab"), &steps);
        let answered = uptime();
        round.push(answered - started);
        // Hush's own account of its wait, from the report's first line
        // ("settled in 31 ms", "no reaction within 90 ms"): the rest of the
        // over-wait is reading the window and writing the report.
        if let Some(ms) = report.as_ref().ok().and_then(|r| {
            let head = r.lines().next()?.strip_suffix(" ms")?;
            head.rsplit(' ').next()?.parse::<f64>().ok()
        }) {
            settled.push(ms);
        }
        let done = lab
            .wait_for(Duration::from_secs(3), since, |e| e["e"] == "done")
            .and_then(|e| e["t"].as_f64());
        let shows = report
            .as_ref()
            .is_ok_and(|r| r.contains(&format!("done {next}\"")));
        match done {
            Some(done) if shows => {
                caught += 1;
                over_wait.push(answered - done);
            }
            Some(done) => stale_by.push(done - answered),
            None => {}
        }
    }
    json!({
        "runs": runs,
        "caught": caught,
        "over_wait_ms": spread(&over_wait),
        "stale_by_ms": spread(&stale_by),
        "round_ms": spread(&round),
        "settle_ms": spread(&settled),
    })
}
