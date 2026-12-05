//! What a run found: a terminal summary, and one HTML page to read or share.

use std::fmt::Write;

use serde_json::Value;

fn num(v: &Value) -> String {
    match v.as_f64() {
        Some(n) if n.fract() == 0.0 => format!("{n:.0}"),
        Some(n) => format!("{n:.1}"),
        None => "–".into(),
    }
}

fn esc(raw: &str) -> String {
    raw.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
}

fn items<'a>(v: &'a Value, key: &str) -> &'a [Value] {
    v[key].as_array().map_or(&[], Vec::as_slice)
}

/// The summary printed when a run ends.
pub(crate) fn text(r: &Value) -> String {
    let mut out = format!(
        "Hush Bench · Hush {} · macOS {} · {} runs per reaction · {} s\n\n",
        r["hush"].as_str().unwrap_or(""),
        r["macos"].as_str().unwrap_or(""),
        r["runs"],
        num(&r["seconds"])
    );
    out.push_str(
        "settle            caught  over-wait p50/p95  (Hush's settle p50) | +wait caught  over-wait p50/p95\n",
    );
    for s in items(&r["settle"], "shapes") {
        let (a, w) = (&s["act"], &s["act_then_wait"]);
        let _ = writeln!(
            out,
            "  {:<15} {:>3}/{:<3} {:>7} / {:<7} ms ({:>5} ms)      | {:>3}/{:<3}   {:>7} / {:<7} ms",
            s["button"].as_str().unwrap_or(""),
            a["caught"],
            a["runs"],
            num(&a["over_wait_ms"]["p50"]),
            num(&a["over_wait_ms"]["p95"]),
            num(&a["settle_ms"]["p50"]),
            w["caught"],
            w["runs"],
            num(&w["over_wait_ms"]["p50"]),
            num(&w["over_wait_ms"]["p95"]),
        );
    }
    out.push_str("refs kept\n");
    for c in items(&r["refs"], "changes") {
        let _ = writeln!(
            out,
            "  {:<12} {}/{} rows keep their ref",
            c["change"].as_str().unwrap_or(""),
            c["kept_ref"],
            c["rows_seen_in_both"]
        );
    }
    let typing = items(&r["typing"], "samples");
    let exact = typing.iter().filter(|s| s["exact"] == true).count();
    let _ = writeln!(out, "typing exact      {exact}/{} samples", typing.len());
    for s in typing.iter().filter(|s| s["exact"] != true) {
        let _ = writeln!(out, "  missed {}: got {}", s["sample"], s["got"]);
    }
    let size = &r["size"];
    let _ = writeln!(
        out,
        "size (600)      first read {} ms, {} tokens · repeat {} ms, {} tokens · screenshot {} ms, {} KB",
        num(&size["first_read_ms"]),
        size["first_tokens"],
        num(&size["repeat_read_ms"]["p50"]),
        size["repeat_tokens"],
        num(&size["screenshot_ms"]),
        size["screenshot_kb"]
    );
    let t = &r["timing"];
    let _ = writeln!(
        out,
        "timing            {}/{} keys · off schedule p50 {} ms, p99 {} ms",
        t["arrived"],
        t["scheduled"],
        num(&t["off_schedule_ms"]["p50"]),
        num(&t["off_schedule_ms"]["p99"])
    );
    let p = &r["sessions"];
    let _ = writeln!(
        out,
        "sessions          {} at once · {} reads/s · read p50 {} ms, p95 {} ms",
        p["sessions"],
        p["reads_per_s"],
        num(&p["read_ms"]["p50"]),
        num(&p["read_ms"]["p95"])
    );
    let d = &r["disturbances"];
    let _ = writeln!(
        out,
        "disturbed         activated {} · front {} · clipboard {}\n",
        d["activated"], d["front_samples"], d["clipboard"]
    );
    out
}

/// One self-contained page with the same numbers, drawn.
pub(crate) fn html(r: &Value) -> String {
    let mut settle = String::new();
    let shapes = items(&r["settle"], "shapes");
    let longest = shapes
        .iter()
        .flat_map(|s| [&s["act"], &s["act_then_wait"]])
        .filter_map(|m| m["over_wait_ms"]["p95"].as_f64())
        .fold(1.0, f64::max);
    for s in shapes {
        let _ = write!(
            settle,
            "<tr><th>{}<small>{}</small></th>",
            esc(s["button"].as_str().unwrap_or("")),
            esc(s["what"].as_str().unwrap_or(""))
        );
        for m in [&s["act"], &s["act_then_wait"]] {
            let caught = m["caught"].as_f64().unwrap_or(0.0);
            let runs = m["runs"].as_f64().unwrap_or(1.0).max(1.0);
            let p50 = m["over_wait_ms"]["p50"].as_f64();
            let width = p50.map_or(0.0, |v| (v / longest * 100.0).clamp(0.0, 100.0));
            let class = if caught == runs { "good" } else { "warn" };
            let _ = write!(
                settle,
                "<td><span class=\"pill {class}\">{caught:.0}/{runs:.0}</span></td>\
                 <td class=\"bar\"><i style=\"width:{width:.1}%\"></i><b>{} ms</b><small>p95 {}</small></td>",
                num(&m["over_wait_ms"]["p50"]),
                num(&m["over_wait_ms"]["p95"])
            );
        }
        settle.push_str("</tr>");
    }
    let mut refs = String::new();
    for c in items(&r["refs"], "changes") {
        let kept = c["kept_ref"].as_f64().unwrap_or(0.0);
        let seen = c["rows_seen_in_both"].as_f64().unwrap_or(0.0).max(1.0);
        let _ = write!(
            refs,
            "<div class=\"tile\"><small>{}</small><b>{kept:.0}/{seen:.0}</b><span>rows keep their ref</span></div>",
            esc(c["change"].as_str().unwrap_or(""))
        );
    }
    let mut typing = String::new();
    for s in items(&r["typing"], "samples") {
        let ok = s["exact"] == true;
        let _ = write!(
            typing,
            "<tr><th>{}</th><td>{}</td><td><span class=\"pill {}\">{}</span></td><td>{} chars/s</td></tr>",
            esc(s["sample"].as_str().unwrap_or("")),
            s["chars"],
            if ok { "good" } else { "bad" },
            if ok { "exact" } else { "differs" },
            num(&s["chars_per_s"])
        );
    }
    let (size, t, p, d) = (&r["size"], &r["timing"], &r["sessions"], &r["disturbances"]);
    let disturbed = ["activated", "front_samples", "clipboard"]
        .iter()
        .map(|k| d[*k].as_u64().unwrap_or(0))
        .sum::<u64>();
    format!(
        r#"<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hush Bench</title><style>{STYLE}</style></head><body><main>
<header><h1>Hush Bench</h1><p>Hush {hush} · macOS {macos} · {runs} runs per reaction · {seconds} s · in the lane, while the user works</p></header>
<section class="tiles">
<div class="tile {dclass}"><small>Disturbed the user</small><b>{disturbed}</b><span>activations, front-app samples, clipboard writes</span></div>
<div class="tile"><small>600-button window</small><b>{first_ms} ms</b><span>first read, {first_tokens} tokens</span></div>
<div class="tile"><small>Same window again</small><b>{repeat_ms} ms</b><span>{repeat_tokens} tokens</span></div>
<div class="tile"><small>Timeline, 40 keys at 50 ms</small><b>{off50} ms</b><span>off schedule p50 · p99 {off99} ms · {arrived}/{scheduled} arrived</span></div>
<div class="tile"><small>{sessions} sessions at once</small><b>{rps}/s</b><span>reads · p95 {read95} ms</span></div>
</section>
<h2>Settle</h2><p class="note">When the app really finished (its own log) against when Hush answered. <em>Caught</em> means the answer already showed the result; over-wait is how long after the app finished it came.</p>
<table class="settle"><thead><tr><th></th><th colspan="2">act</th><th colspan="2">act, then wait for the result</th></tr></thead><tbody>{settle}</tbody></table>
<h2>Refs that survive</h2><section class="tiles">{refs}</section>
<h2>Typing</h2><table class="typing"><tbody>{typing}</tbody></table>
</main></body></html>
"#,
        hush = esc(r["hush"].as_str().unwrap_or("")),
        macos = esc(r["macos"].as_str().unwrap_or("")),
        runs = r["runs"],
        seconds = num(&r["seconds"]),
        dclass = if disturbed == 0 { "good" } else { "bad" },
        first_ms = num(&size["first_read_ms"]),
        first_tokens = size["first_tokens"],
        repeat_ms = num(&size["repeat_read_ms"]["p50"]),
        repeat_tokens = size["repeat_tokens"],
        off50 = num(&t["off_schedule_ms"]["p50"]),
        off99 = num(&t["off_schedule_ms"]["p99"]),
        arrived = t["arrived"],
        scheduled = t["scheduled"],
        sessions = p["sessions"],
        rps = num(&p["reads_per_s"]),
        read95 = num(&p["read_ms"]["p95"]),
    )
}

const STYLE: &str = "\
:root{--bg:#f7f7f5;--card:#fff;--ink:#16161a;--dim:#6b6b76;--line:#e6e6e2;--accent:#6d5efc;--good:#14833b;--warn:#b25e09;--bad:#c22a2a}\
@media (prefers-color-scheme:dark){:root{--bg:#0d0d10;--card:#17171c;--ink:#f2f2f4;--dim:#9a9aa6;--line:#26262e;--accent:#8f84ff;--good:#4ade80;--warn:#fbbf24;--bad:#f87171}}\
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,system-ui,sans-serif}\
main{max-width:980px;margin:0 auto;padding:36px 16px 64px}h1{margin:0;font-size:28px;letter-spacing:-.02em}\
header p,.note{color:var(--dim);margin:4px 0 0}h2{margin:36px 0 8px;font-size:18px}\
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-top:20px}\
.tile{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px}\
.tile small{display:block;color:var(--dim);font-size:12px}.tile b{display:block;font-size:26px;letter-spacing:-.02em;font-variant-numeric:tabular-nums}\
.tile span{color:var(--dim);font-size:12px}.tile.good b{color:var(--good)}.tile.bad b{color:var(--bad)}\
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:14px;overflow:hidden;margin-top:12px}\
th,td{padding:10px 12px;border-top:1px solid var(--line);text-align:left;vertical-align:middle;font-variant-numeric:tabular-nums}\
thead th{border-top:0;color:var(--dim);font-weight:500;font-size:13px}th small{display:block;color:var(--dim);font-weight:400;font-size:12px}\
.bar{position:relative;min-width:150px}.bar i{position:absolute;left:12px;top:50%;height:8px;margin-top:-4px;border-radius:4px;background:var(--accent);opacity:.25;max-width:calc(100% - 24px)}\
.bar b{position:relative;font-weight:600}.bar small{position:relative;color:var(--dim);margin-left:6px}\
.pill{font-size:12px;font-weight:600;border-radius:999px;padding:2px 9px;background:var(--line)}\
.pill.good{color:var(--good)}.pill.warn{color:var(--warn)}.pill.bad{color:var(--bad)}\
@media (max-width:640px){.settle th small{display:none}.bar{min-width:90px}}";

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn missing_numbers_show_as_a_dash_and_text_is_escaped() {
        assert_eq!(num(&Value::Null), "–");
        assert_eq!(num(&serde_json::json!(3.0)), "3");
        assert_eq!(num(&serde_json::json!(3.25)), "3.2");
        assert_eq!(esc("<a href=\"x\">"), "&lt;a href=&quot;x&quot;&gt;");
    }
}
