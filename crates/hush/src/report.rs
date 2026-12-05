//! `hush test --report`: what CI reads (JUnit XML, which GitHub Actions,
//! CircleCI and GitLab all show) and what a person reads (one HTML page with
//! each failure's outline, picture and movie next to it).

use std::fmt::Write;

/// One test file and every time it ran (more than once with `--repeat`).
pub(crate) struct Case {
    pub(crate) name: String,
    pub(crate) runs: Vec<Run>,
}

pub(crate) struct Run {
    pub(crate) seconds: f64,
    pub(crate) failure: Option<Fail>,
}

pub(crate) struct Fail {
    pub(crate) line: usize,
    pub(crate) text: String,
    pub(crate) reason: String,
    /// The outline of the window when it failed.
    pub(crate) outline: Option<String>,
    /// What it left in the results folder, by file name: a picture
    /// (`.jpg`) and a movie (`.mp4`).
    pub(crate) files: Vec<String>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Status {
    Passed,
    Failed,
    /// Passed some runs and failed others.
    Flaky,
}

impl Case {
    pub(crate) fn status(&self) -> Status {
        let failed = self.failed();
        if failed == 0 {
            Status::Passed
        } else if failed == self.runs.len() {
            Status::Failed
        } else {
            Status::Flaky
        }
    }

    pub(crate) fn failed(&self) -> usize {
        self.runs.iter().filter(|run| run.failure.is_some()).count()
    }

    fn seconds(&self) -> f64 {
        self.runs.iter().map(|run| run.seconds).sum()
    }

    /// The first failure, which is what a report shows for the case.
    fn first_failure(&self) -> Option<&Fail> {
        self.runs.iter().find_map(|run| run.failure.as_ref())
    }
}

/// JUnit XML: one `testcase` per file. A flaky case is a failure, so CI
/// goes red, with a message that says it passed some runs.
pub(crate) fn junit(cases: &[Case], seconds: f64) -> String {
    let failures = cases
        .iter()
        .filter(|case| case.status() != Status::Passed)
        .count();
    let mut out = String::from("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n");
    let _ = writeln!(
        out,
        "<testsuites name=\"hush\" tests=\"{}\" failures=\"{failures}\" time=\"{seconds:.3}\">",
        cases.len()
    );
    let _ = writeln!(
        out,
        "  <testsuite name=\"hush\" tests=\"{}\" failures=\"{failures}\" time=\"{seconds:.3}\">",
        cases.len()
    );
    for case in cases {
        let _ = write!(
            out,
            "    <testcase classname=\"hush\" name=\"{}\" time=\"{:.3}\"",
            xml(&case.name),
            case.seconds()
        );
        let Some(fail) = case.first_failure() else {
            out.push_str("/>\n");
            continue;
        };
        let message = match case.status() {
            Status::Flaky => format!(
                "flaky: failed {} of {} runs; first at line {}: {}",
                case.failed(),
                case.runs.len(),
                fail.line,
                fail.reason
            ),
            _ => format!("line {} `{}`: {}", fail.line, fail.text, fail.reason),
        };
        out.push_str(">\n");
        let _ = writeln!(
            out,
            "      <failure message=\"{}\">{}</failure>",
            xml(&message),
            xml(fail.outline.as_deref().unwrap_or(""))
        );
        if !fail.files.is_empty() {
            let _ = writeln!(
                out,
                "      <system-out>{}</system-out>",
                xml(&fail.files.join("\n"))
            );
        }
        out.push_str("    </testcase>\n");
    }
    out.push_str("  </testsuite>\n</testsuites>\n");
    out
}

/// One self-contained page. Pictures and movies are linked by file name,
/// so the page works where it was written, next to them.
pub(crate) fn html(cases: &[Case], seconds: f64) -> String {
    let count = |status| cases.iter().filter(|c| c.status() == status).count();
    let (passed, failed, flaky) = (
        count(Status::Passed),
        count(Status::Failed),
        count(Status::Flaky),
    );
    let mut rows = String::new();
    for case in cases {
        let (class, word) = match case.status() {
            Status::Passed => ("pass", "passed"),
            Status::Failed => ("fail", "failed"),
            Status::Flaky => ("flaky", "flaky"),
        };
        let runs = match case.runs.len() {
            1 => String::new(),
            n => format!(" · {}/{n} runs passed", n - case.failed()),
        };
        let _ = write!(
            rows,
            "<section class=\"case {class}\"><header><span class=\"badge\">{word}</span>\
             <h2>{}</h2><span class=\"time\">{:.2} s{runs}</span></header>",
            xml(&case.name),
            case.seconds()
        );
        if let Some(fail) = case.first_failure() {
            let _ = write!(
                rows,
                "<p class=\"where\">line {} <code>{}</code></p><p class=\"why\">{}</p>",
                fail.line,
                xml(&fail.text),
                xml(&fail.reason)
            );
            for file in &fail.files {
                let path = xml(file);
                if file.ends_with(".jpg") {
                    let _ = write!(
                        rows,
                        "<img src=\"{path}\" alt=\"The window when it failed\">"
                    );
                } else if file.ends_with(".mp4") {
                    let _ = write!(rows, "<video src=\"{path}\" controls muted></video>");
                }
            }
            if let Some(outline) = &fail.outline {
                let _ = write!(
                    rows,
                    "<details><summary>Outline when it failed</summary><pre>{}</pre></details>",
                    xml(outline)
                );
            }
        }
        rows.push_str("</section>\n");
    }
    format!(
        "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">\
<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\
<title>Hush test report</title><style>{STYLE}</style></head><body><main>\
<h1>Hush test report</h1><p class=\"summary\"><b>{}</b> tests · <span class=\"pass\">{passed} passed</span> · \
<span class=\"fail\">{failed} failed</span> · <span class=\"flaky\">{flaky} flaky</span> · {seconds:.2} s</p>\n\
{rows}</main></body></html>\n",
        cases.len()
    )
}

const STYLE: &str = "\
:root{--bg:#fafaf9;--card:#fff;--ink:#1c1917;--dim:#78716c;--line:#e7e5e4;--pass:#15803d;--fail:#b91c1c;--flaky:#b45309}\
@media (prefers-color-scheme:dark){:root{--bg:#0c0a09;--card:#1c1917;--ink:#f5f5f4;--dim:#a8a29e;--line:#292524;--pass:#4ade80;--fail:#f87171;--flaky:#fbbf24}}\
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,system-ui,sans-serif}\
main{max-width:880px;margin:0 auto;padding:32px 16px}h1{margin:0 0 4px;font-size:24px}\
.summary{color:var(--dim);margin:0 0 24px}.pass{color:var(--pass)}.fail{color:var(--fail)}.flaky{color:var(--flaky)}\
.case{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:0 0 12px}\
.case header{display:flex;align-items:center;gap:10px;flex-wrap:wrap}h2{margin:0;font-size:16px;flex:1}\
.badge{font-size:12px;font-weight:600;border-radius:999px;padding:2px 8px;color:var(--card)}\
.case.pass .badge{background:var(--pass)}.case.fail .badge{background:var(--fail)}.case.flaky .badge{background:var(--flaky)}\
.time{color:var(--dim);font-size:13px;font-variant-numeric:tabular-nums}.where{margin:10px 0 2px}.why{margin:0 0 10px}\
code,pre{font:13px/1.45 ui-monospace,Menlo,monospace}pre{overflow:auto;background:var(--bg);padding:10px;border-radius:8px}\
img,video{display:block;max-width:100%;border-radius:8px;border:1px solid var(--line);margin:8px 0}summary{cursor:pointer;color:var(--dim)}";

fn xml(raw: &str) -> String {
    raw.chars()
        .filter(|&c| c == '\n' || c == '\t' || c >= ' ')
        .fold(String::with_capacity(raw.len()), |mut out, c| {
            match c {
                '&' => out.push_str("&amp;"),
                '<' => out.push_str("&lt;"),
                '>' => out.push_str("&gt;"),
                '"' => out.push_str("&quot;"),
                c => out.push(c),
            }
            out
        })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fail(line: usize) -> Option<Fail> {
        Some(Fail {
            line,
            text: "expect text \"Saved\"".into(),
            reason: "no text \"Saved\" <in> the window".into(),
            outline: Some("e1 window \"Doc\"".into()),
            files: vec!["save.jpg".into(), "save.mp4".into()],
        })
    }

    fn cases() -> Vec<Case> {
        let run = |failure| Run {
            seconds: 0.5,
            failure,
        };
        vec![
            Case {
                name: "open".into(),
                runs: vec![run(None), run(None)],
            },
            Case {
                name: "save".into(),
                runs: vec![run(fail(4)), run(fail(4))],
            },
            Case {
                name: "sync".into(),
                runs: vec![run(None), run(fail(7))],
            },
        ]
    }

    #[test]
    fn a_case_that_passes_some_runs_is_flaky() {
        let statuses: Vec<Status> = cases().iter().map(Case::status).collect();
        assert_eq!(statuses, [Status::Passed, Status::Failed, Status::Flaky]);
    }

    #[test]
    fn junit_counts_flaky_cases_as_failures_and_escapes_xml() {
        let report = junit(&cases(), 3.0);
        assert!(report.contains("tests=\"3\" failures=\"2\""), "{report}");
        assert!(
            report.contains("<testcase classname=\"hush\" name=\"open\" time=\"1.000\"/>"),
            "{report}"
        );
        assert!(
            report.contains("flaky: failed 1 of 2 runs; first at line 7"),
            "{report}"
        );
        assert!(report.contains("&lt;in&gt;"), "{report}");
        assert!(report.contains("e1 window &quot;Doc&quot;"), "{report}");
    }

    #[test]
    fn html_shows_each_failure_with_what_it_left() {
        let page = html(&cases(), 3.0);
        assert!(page.contains("1 passed</span>"), "{page}");
        assert!(page.contains("1 flaky</span>"), "{page}");
        assert!(page.contains("1/2 runs passed"), "{page}");
        assert!(page.contains("<img src=\"save.jpg\""), "{page}");
        assert!(page.contains("<video src=\"save.mp4\""), "{page}");
        assert!(!page.contains("<in>"), "escaped: {page}");
    }
}
