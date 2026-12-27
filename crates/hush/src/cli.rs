//! The shell commands, run against one engine. The daemon and the in-process
//! fallback both call `command`, so a command answers the same either way.

use std::path::Path;

use hush_core::{Opening, Platform, Ref, ScriptLanguage};
use hush_engine::{Engine, ObserveOptions};

/// Runs one shell command (`args[0]` is the verb) and returns its output.
pub(crate) fn command<P: Platform>(
    engine: &mut Engine<P>,
    args: &[String],
) -> Result<String, String> {
    let (verb, rest) = args
        .split_first()
        .ok_or("missing command; run hush --help")?;
    let flags = Flags::parse(rest);
    match verb.as_str() {
        "run" => crate::workflows::run(engine, rest),
        "apps" => engine
            .apps(flags.positional.first().map(String::as_str))
            .map_err(|e| e.to_string()),
        "observe" if flags.switch("--menus") => {
            engine.menus(&flags.app()?).map_err(|e| e.to_string())
        }
        "observe" => {
            let app = flags.app()?;
            let options = ObserveOptions {
                window: flags.value("--window"),
                focus: flags.reference("--focus")?,
                full: flags.switch("--full"),
            };
            engine.observe(&app, options).map_err(|e| e.to_string())
        }
        "act" => {
            let app = flags.app()?;
            let steps: Vec<String> = flags.positional[1..].to_vec();
            engine
                .act_with_options(
                    &app,
                    flags.value("--window"),
                    &steps,
                    false,
                    flags.switch("--full"),
                )
                .map_err(|e| e.to_string())
        }
        "plan" => {
            let app = flags.app()?;
            if flags.named.len() != 1 {
                return Err("plan requires exactly one --window and no other flags".into());
            }
            let title = flags
                .value("--window")
                .ok_or("plan requires --window TITLE")?;
            engine
                .plan(&app, title, &flags.positional[1..])
                .map_err(|e| e.to_string())
        }
        "timeline" => {
            let app = flags.app()?;
            // `-` was replaced with stdin's lines by `with_stdin_events`.
            let events: Vec<String> = flags.positional[1..].to_vec();
            engine
                .timeline(&app, flags.value("--window"), &events)
                .map_err(|e| e.to_string())
        }
        "script" => {
            let app = flags.app()?;
            let source = flags.positional.get(1).ok_or("script needs SOURCE")?;
            let language = if flags.switch("--js") {
                ScriptLanguage::JavaScript
            } else {
                ScriptLanguage::AppleScript
            };
            engine
                .script(&app, source, language)
                .map_err(|e| e.to_string())
        }
        "record" => {
            let app = flags.app()?;
            if flags.switch("--stop") {
                engine.record_stop(
                    flags.value("--label"),
                    flags.value("--out"),
                    flags.switch("--captions"),
                )
            } else {
                engine.record_start(&app, flags.value("--window"))
            }
            .map_err(|e| e.to_string())
        }
        "controls" => {
            let path = flags.value("--out").ok_or("controls needs --out FILE")?;
            let view = engine
                .controls(&flags.app()?, flags.value("--window"))
                .map_err(|e| e.to_string())?;
            crate::view::write_controls(&view, path)
        }
        "view" => {
            let app = flags.app()?;
            let json = flags.switch("--json");
            let path = match flags.value("--out") {
                Some(path) => path,
                None if json => return Err("view --json needs --out FILE".into()),
                None => DEFAULT_VIEW,
            };
            let width = flags
                .value("--width")
                .and_then(|w| w.parse().ok())
                .unwrap_or(1600);
            let xray = engine
                .xray(&app, flags.value("--window"), width)
                .map_err(|e| e.to_string())?;
            if json {
                return crate::view::write_json(&xray, path);
            }
            std::fs::write(path, xray.html()).map_err(|e| format!("couldn't write {path}: {e}"))?;
            Ok(format!(
                "{path} · {} elements · open it to see what an agent sees in \"{}\"\n",
                xray.marks.len(),
                xray.title
            ))
        }
        "see" => {
            let app = flags.app()?;
            let width = flags
                .value("--width")
                .and_then(|w| w.parse().ok())
                .unwrap_or(960);
            let image = engine
                .see(
                    &app,
                    flags.value("--window"),
                    flags.reference("--ref")?,
                    width,
                )
                .map_err(|e| e.to_string())?;
            let path = flags.value("--out").unwrap_or(DEFAULT_OUT);
            std::fs::write(path, &image.jpeg).map_err(|e| format!("couldn't write {path}: {e}"))?;
            Ok(format!(
                "{path} · {}x{} · {} KB\n",
                image.width,
                image.height,
                image.jpeg.len() / 1024
            ))
        }
        "open" => {
            let (app, opening) = opening(rest)?;
            engine.open(&app, &opening).map_err(|e| e.to_string())
        }
        "test" => crate::test_cmd::run(engine, &flags),
        "save" => {
            flags.app()?;
            let path = flags
                .positional
                .get(1)
                .ok_or("save needs APP FILE; the file gets a test hush test can run")?;
            let text = engine.save().map_err(|e| e.to_string())?;
            std::fs::write(path, &text).map_err(|e| format!("couldn't write {path}: {e}"))?;
            let steps = text
                .lines()
                .filter(|line| {
                    !line.starts_with('#')
                        && !line.starts_with("app ")
                        && !line.starts_with("window")
                })
                .count();
            Ok(format!(
                "{path} · {steps} steps · run it with hush test {path}\n"
            ))
        }
        other => Err(format!("unknown command '{other}'; run hush --help")),
    }
}

/// `open APP [--new] [--env NAME=VALUE]... [-- ARG...]`.
fn opening(args: &[String]) -> Result<(String, Opening), String> {
    let mut opening = Opening::default();
    let mut app = None;
    let mut iter = args.iter();
    while let Some(arg) = iter.next() {
        match arg.as_str() {
            "--" => {
                opening.args.extend(iter.by_ref().cloned());
            }
            "--new" => opening.new_instance = true,
            "--env" => {
                let pair = iter.next().ok_or("--env needs NAME=VALUE")?;
                let (name, value) = pair
                    .split_once('=')
                    .ok_or_else(|| format!("--env needs NAME=VALUE, not {pair}"))?;
                opening.env.push((name.to_owned(), value.to_owned()));
            }
            _ if app.is_none() => app = Some(arg.clone()),
            other => {
                return Err(format!(
                    "unexpected {other}; arguments for the app go after --"
                ));
            }
        }
    }
    Ok((app.ok_or("missing APP; run hush --help")?, opening))
}

const DEFAULT_OUT: &str = "hush-see.jpg";
const DEFAULT_VIEW: &str = "hush-view.html";

/// The arguments with an output path made absolute against `cwd`, for a
/// daemon whose working directory is not the caller's.
pub(crate) fn with_absolute_out(args: &[String], cwd: &Path) -> Vec<String> {
    let mut args = args.to_vec();
    if args.first().map(String::as_str) == Some("run") {
        if let Some(file) = args.get_mut(1) {
            *file = cwd.join(&*file).to_string_lossy().into_owned();
        }
        return args;
    }
    if args.first().map(String::as_str) == Some("save") {
        if let Some(file) = args.get_mut(2) {
            *file = cwd.join(&*file).to_string_lossy().into_owned();
        }
        return args;
    }
    if args.first().map(String::as_str) == Some("test") {
        // Every path: the test files and folders, and the results folder;
        // not the count after --repeat.
        let mut after = "";
        for arg in args.iter_mut().skip(1) {
            if after == "--out" || (after != "--repeat" && !arg.starts_with("--")) {
                *arg = cwd.join(&*arg).to_string_lossy().into_owned();
            }
            after = match arg.as_str() {
                "--out" => "--out",
                "--repeat" => "--repeat",
                _ => "",
            };
        }
        if !args.iter().any(|a| a == "--out") {
            args.push("--out".into());
            args.push(
                cwd.join(crate::test_cmd::DEFAULT_RESULTS)
                    .to_string_lossy()
                    .into_owned(),
            );
        }
        return args;
    }
    let default = match args.first().map(String::as_str) {
        Some("see") => Some(DEFAULT_OUT),
        Some("record" | "controls") => None,
        Some("view") => (!Flags::parse(&args[1..]).switch("--json")).then_some(DEFAULT_VIEW),
        _ => return args,
    };
    match (args.iter().position(|a| a == "--out"), default) {
        (Some(at), _) if at + 1 < args.len() => {
            args[at + 1] = cwd.join(&args[at + 1]).to_string_lossy().into_owned();
        }
        (None, Some(default)) => {
            args.push("--out".into());
            args.push(cwd.join(default).to_string_lossy().into_owned());
        }
        _ => {}
    }
    args
}

/// `timeline APP -` with the events read from `input`, one per line. It runs in the calling
/// process, before a request goes to the daemon, which has no stdin of its own.
pub(crate) fn with_stdin_events(
    args: &[String],
    input: impl std::io::Read,
) -> Result<Vec<String>, String> {
    if args.first().map(String::as_str) != Some("timeline")
        || args.last().map(String::as_str) != Some("-")
    {
        return Ok(args.to_vec());
    }
    let text = std::io::read_to_string(input)
        .map_err(|e| format!("couldn't read events from stdin: {e}"))?;
    let mut expanded = args[..args.len() - 1].to_vec();
    expanded.extend(text.lines().map(str::to_owned));
    Ok(expanded)
}

/// `--name value` options, `--name` switches, and the rest in order.
pub(crate) struct Flags {
    pub(crate) positional: Vec<String>,
    named: Vec<(String, Option<String>)>,
}

impl Flags {
    const VALUED: [&'static str; 7] = [
        "--window", "--focus", "--ref", "--width", "--out", "--label", "--repeat",
    ];

    fn parse(args: &[String]) -> Flags {
        let mut flags = Flags {
            positional: Vec::new(),
            named: Vec::new(),
        };
        let mut iter = args.iter();
        while let Some(arg) = iter.next() {
            if Self::VALUED.contains(&arg.as_str()) {
                flags.named.push((arg.clone(), iter.next().cloned()));
            } else if arg.starts_with("--") {
                flags.named.push((arg.clone(), None));
            } else {
                flags.positional.push(arg.clone());
            }
        }
        flags
    }

    fn app(&self) -> Result<String, String> {
        self.positional
            .first()
            .cloned()
            .ok_or_else(|| "missing APP; run hush --help".into())
    }

    pub(crate) fn value(&self, name: &str) -> Option<&str> {
        self.named
            .iter()
            .find(|(n, _)| n == name)
            .and_then(|(_, v)| v.as_deref())
    }

    pub(crate) fn switch(&self, name: &str) -> bool {
        self.named.iter().any(|(n, _)| n == name)
    }

    fn reference(&self, name: &str) -> Result<Option<Ref>, String> {
        self.value(name)
            .map(|r| Ref::parse(r).ok_or_else(|| format!("{name} needs a ref like b3, got '{r}'")))
            .transpose()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn strings(args: &[&str]) -> Vec<String> {
        args.iter().map(|a| a.to_string()).collect()
    }

    #[test]
    fn timeline_events_come_from_stdin_with_a_dash() {
        let input = "0 tap a\n100 tap b\n".as_bytes();
        assert_eq!(
            with_stdin_events(
                &strings(&["timeline", "Piano", "--window", "W", "-"]),
                input
            )
            .unwrap(),
            strings(&["timeline", "Piano", "--window", "W", "0 tap a", "100 tap b"])
        );
        let untouched = strings(&["act", "Notes", "-"]);
        assert_eq!(
            with_stdin_events(&untouched, "x".as_bytes()).unwrap(),
            untouched
        );
    }

    #[test]
    fn test_paths_and_the_results_folder_are_made_absolute() {
        let cwd = Path::new("/work");
        assert_eq!(
            with_absolute_out(&strings(&["test", "a.hush", "--record", "/abs/b"]), cwd),
            strings(&[
                "test",
                "/work/a.hush",
                "--record",
                "/abs/b",
                "--out",
                "/work/hush-results"
            ])
        );
        assert_eq!(
            with_absolute_out(&strings(&["test", "tests", "--out", "out"]), cwd),
            strings(&["test", "/work/tests", "--out", "/work/out"])
        );
        assert_eq!(
            with_absolute_out(
                &strings(&["test", "t", "--repeat", "3", "--report", "--out", "o"]),
                cwd
            ),
            strings(&[
                "test", "/work/t", "--repeat", "3", "--report", "--out", "/work/o"
            ])
        );
    }

    #[test]
    fn see_output_is_made_absolute() {
        let cwd = Path::new("/work");
        assert_eq!(
            with_absolute_out(&strings(&["see", "Notes", "--out", "a.jpg"]), cwd),
            strings(&["see", "Notes", "--out", "/work/a.jpg"])
        );
        assert_eq!(
            with_absolute_out(&strings(&["see", "Notes", "--out", "/tmp/a.jpg"]), cwd),
            strings(&["see", "Notes", "--out", "/tmp/a.jpg"])
        );
        assert_eq!(
            with_absolute_out(&strings(&["see", "Notes"]), cwd),
            strings(&["see", "Notes", "--out", "/work/hush-see.jpg"])
        );
        assert_eq!(
            with_absolute_out(&strings(&["view", "Notes"]), cwd),
            strings(&["view", "Notes", "--out", "/work/hush-view.html"])
        );
        assert_eq!(
            with_absolute_out(&strings(&["act", "Notes", "--out"]), cwd),
            strings(&["act", "Notes", "--out"])
        );
    }

    #[test]
    fn controls_only_writes_to_the_callers_explicit_path() {
        let cwd = Path::new("/work");
        let args = strings(&["controls", "Notes"]);
        assert_eq!(with_absolute_out(&args, cwd), args);
        assert_eq!(
            with_absolute_out(&strings(&["controls", "Notes", "--out", "a.json"]), cwd),
            strings(&["controls", "Notes", "--out", "/work/a.json"])
        );
    }

    #[test]
    fn json_view_keeps_the_callers_path_and_never_defaults_to_html() {
        let cwd = Path::new("/work");
        let args = strings(&["view", "--json", "Notes"]);
        assert_eq!(with_absolute_out(&args, cwd), args);
        assert_eq!(Flags::parse(&args[1..]).app().unwrap(), "Notes");
        assert_eq!(
            with_absolute_out(
                &strings(&["view", "Notes", "--json", "--out", "a.json"]),
                cwd
            ),
            strings(&["view", "Notes", "--json", "--out", "/work/a.json"])
        );
    }

    #[test]
    fn open_takes_environment_and_arguments_after_the_double_dash() {
        let (app, parsed) = opening(&strings(&[
            "/Apps/Lab.app",
            "--new",
            "--env",
            "HOME=/tmp/h",
            "--",
            "--flag",
            "file.ods",
        ]))
        .unwrap();
        assert_eq!(app, "/Apps/Lab.app");
        assert!(parsed.new_instance);
        assert_eq!(parsed.env, vec![("HOME".into(), "/tmp/h".into())]);
        assert_eq!(parsed.args, strings(&["--flag", "file.ods"]));
        assert!(opening(&strings(&["Lab", "extra"])).is_err());
        assert!(opening(&strings(&["Lab", "--env", "NOEQUALS"])).is_err());
    }
}
