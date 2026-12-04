//! The other suites: refs that survive a list changing, text that types
//! exactly, what a huge window costs, how on time a timeline plays, and
//! reads from several sessions at once.

use std::sync::Arc;
use std::time::{Duration, Instant};

use hush_core::{Platform, approx_tokens};
use hush_engine::{Engine, ObserveOptions};
use serde_json::{Value, json};

use crate::lab::{Lab, uptime};
use crate::stats::spread;

fn full() -> ObserveOptions<'static> {
    ObserveOptions {
        window: Some("Hush Lab"),
        full: true,
        ..ObserveOptions::default()
    }
}

/// The ref of each "Row N" line in an outline, by the row's text.
fn row_refs(outline: &str) -> Vec<(String, String)> {
    outline
        .lines()
        .filter_map(|line| {
            let line = line.trim_start();
            let (r, rest) = line.split_once(' ')?;
            let text = rest.split('"').nth(1)?;
            text.starts_with("Row ")
                .then(|| (text.to_owned(), r.to_owned()))
        })
        .collect()
}

/// Refs: after the list reorders, grows at the top or renames a row, how
/// many rows still visible keep the ref the agent already knows.
pub(crate) fn refs<P: Platform>(engine: &mut Engine<P>, lab: &Lab) -> Value {
    let mut out = Vec::new();
    for change in ["Reorder", "Insert top", "Rename row"] {
        let _ = engine.act(
            "HushLab",
            Some("Hush Lab"),
            &["click button \"Reset rows\"".into()],
        );
        let before = row_refs(&engine.observe("HushLab", full()).unwrap_or_default());
        let since = lab.mark();
        let _ = engine.act(
            "HushLab",
            Some("Hush Lab"),
            &[format!("click button \"{change}\"")],
        );
        let _ = lab.wait_for(Duration::from_secs(2), since, |e| e["e"] == "rows");
        let after = row_refs(&engine.observe("HushLab", full()).unwrap_or_default());
        let both: Vec<_> = before
            .iter()
            .filter_map(|(text, r)| {
                after
                    .iter()
                    .find(|(other, _)| other == text)
                    .map(|(_, now)| r == now)
            })
            .collect();
        let kept = both.iter().filter(|kept| **kept).count();
        out.push(json!({ "change": change, "rows_seen_in_both": both.len(), "kept_ref": kept }));
    }
    json!({ "changes": out })
}

/// Text that must arrive exactly, character for character.
const SAMPLES: [(&str, &str); 7] = [
    (
        "ascii",
        "The quick brown fox jumps over the lazy dog 0123456789",
    ),
    ("symbols", "{}[]()<>\\\"'`~!@#$%^&*-_=+|;:,./?"),
    ("accents", "Crème brûlée, naïve façade, Ångström, Dvořák"),
    ("emoji", "Ship it 🚀 ✅ 👩‍💻 🇷🇸 👍🏽"),
    ("cjk", "東京タワーへ行きましょう 你好世界 안녕하세요"),
    ("rtl", "مرحبا بالعالم שלום עולם"),
    ("combining", "e\u{301} a\u{308} n\u{303} Z\u{30c}"),
];

/// Typing: each sample typed into a field, compared with what the field
/// holds afterwards, as the app logged it.
pub(crate) fn typing<P: Platform>(engine: &mut Engine<P>, lab: &Lab) -> Value {
    let mut out = Vec::new();
    let long = "Lorem ipsum dolor sit amet. ".repeat(40);
    let samples = SAMPLES
        .iter()
        .map(|(n, t)| (*n, (*t).to_owned()))
        .chain([("long_1120", long)]);
    for (name, text) in samples {
        let quoted = format!("\"{}\"", text.replace('\\', "\\\\").replace('"', "\\\""));
        let since = lab.mark();
        let started = Instant::now();
        let report = engine.act(
            "HushLab",
            Some("Hush Lab"),
            &[
                "click button \"Clear input\"".into(),
                format!("type field \"Input\" {quoted}"),
            ],
        );
        let took = started.elapsed().as_secs_f64();
        // The field's value once it matches, or its last one after a second.
        let _ = lab.wait_for(Duration::from_secs(1), since, |e| {
            e["e"] == "value" && e["v"].as_str() == Some(text.as_str())
        });
        let got = lab
            .events()
            .into_iter()
            .skip(since)
            .rfind(|e| e["e"] == "value")
            .and_then(|e| e["v"].as_str().map(str::to_owned))
            .unwrap_or_default();
        let chars = text.chars().count();
        out.push(json!({
            "sample": name,
            "chars": chars,
            "exact": got == text,
            "ran": report.is_ok_and(|r| !r.contains("stopped")),
            "chars_per_s": (chars as f64 / took).round(),
            "got": if got == text { Value::Null } else { Value::String(got) },
        }));
    }
    json!({ "samples": out })
}

/// Size: a 600-button window read the first time, read again unchanged,
/// and as a screenshot, with what each costs in time and tokens.
pub(crate) fn size<P: Platform>(platform: P) -> Value {
    let mut engine = Engine::new(platform);
    let big = || ObserveOptions {
        window: Some("Lab Big"),
        ..ObserveOptions::default()
    };
    let started = Instant::now();
    let first = engine.observe("HushLab", big()).unwrap_or_default();
    let first_ms = started.elapsed().as_secs_f64() * 1000.0;
    let mut again_ms = Vec::new();
    let mut again = String::new();
    for _ in 0..10 {
        let started = Instant::now();
        again = engine.observe("HushLab", big()).unwrap_or_default();
        again_ms.push(started.elapsed().as_secs_f64() * 1000.0);
    }
    let started = Instant::now();
    let shot = engine.see("HushLab", Some("Lab Big"), None, 960);
    let see_ms = started.elapsed().as_secs_f64() * 1000.0;
    json!({
        "elements": 600,
        "first_read_ms": (first_ms * 10.0).round() / 10.0,
        "first_tokens": approx_tokens(&first),
        "folded": first.contains("more"),
        "repeat_read_ms": spread(&again_ms),
        "repeat_tokens": approx_tokens(&again),
        "screenshot_ms": (see_ms * 10.0).round() / 10.0,
        "screenshot_kb": shot.map(|image| image.jpeg.len() / 1024).unwrap_or(0),
    })
}

/// Timing: 40 key taps 50 ms apart, played by `timeline`, against when
/// the lab received each one.
pub(crate) fn rhythm<P: Platform>(engine: &mut Engine<P>, lab: &Lab) -> Value {
    let _ = engine.act("HushLab", Some("Hush Lab"), &["click group \"Pad\"".into()]);
    let keys = ["a", "s", "d", "f"];
    let events: Vec<String> = (0..40)
        .map(|i| format!("{} tap {} 20", i * 50, keys[i % 4]))
        .collect();
    let since = lab.mark();
    let played = engine.timeline("HushLab", Some("Hush Lab"), &events);
    // Until the last key has arrived, or a second for any that never do.
    let _ = lab.wait_for(Duration::from_secs(1), since, |_| {
        lab.events()
            .iter()
            .skip(since)
            .filter(|e| e["e"] == "key")
            .count()
            >= 40
    });
    let arrivals: Vec<f64> = lab
        .events()
        .into_iter()
        .skip(since)
        .filter(|e| e["e"] == "key")
        .filter_map(|e| e["t"].as_f64())
        .collect();
    let first = arrivals.first().copied().unwrap_or(0.0);
    let off: Vec<f64> = arrivals
        .iter()
        .enumerate()
        .map(|(i, t)| ((t - first) - (i as f64 * 50.0)).abs())
        .collect();
    json!({
        "scheduled": 40,
        "arrived": arrivals.len(),
        "off_schedule_ms": spread(&off),
        "summary": played.unwrap_or_else(|e| e.to_string()),
    })
}

/// Sessions: `sessions` engines on one shared platform, each reading the
/// lab window `reads` times at once, as several agents would.
pub(crate) fn parallel<P>(platform: Arc<P>, sessions: usize, reads: usize) -> Value
where
    P: Platform<Handle: Send> + Send + Sync + 'static,
{
    let started = uptime();
    let threads: Vec<_> = (0..sessions)
        .map(|_| {
            let platform = Arc::clone(&platform);
            std::thread::spawn(move || {
                let mut engine = Engine::new(platform);
                let mut times = Vec::new();
                for _ in 0..reads {
                    let started = Instant::now();
                    let _ = engine.observe("HushLab", full());
                    times.push(started.elapsed().as_secs_f64() * 1000.0);
                }
                times
            })
        })
        .collect();
    let times: Vec<f64> = threads
        .into_iter()
        .flat_map(|t| t.join().unwrap_or_default())
        .collect();
    let seconds = (uptime() - started) / 1000.0;
    json!({
        "sessions": sessions,
        "reads": times.len(),
        "reads_per_s": (times.len() as f64 / seconds).round(),
        "read_ms": spread(&times),
    })
}
