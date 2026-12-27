//! The `hush` binary: `hush mcp` for agents that speak MCP, and the same
//! tools as shell commands for agents that prefer a shell.
//!
//! Everything runs in one per-user host process (see `daemon` and `host`):
//! `hush mcp` pipes the agent to a session there, and shell commands share
//! one engine there, so refs, diffs and app watching carry over between
//! commands. When no host can be reached, or `HUSH_NO_DAEMON` is set, a
//! command or MCP session runs in its own process.

mod cli;
mod daemon;
mod host;
mod limits;
mod platform;
mod report;
mod setup;
mod signals;
mod test_cmd;
mod view;
mod workflows;

use std::io::{self, Write};
use std::process::ExitCode;

use hush_engine::Engine;

const USAGE: &str = "\
hush: background computer use for any agent

usage:
  hush setup [--skills-dir DIR]             check permissions, install the skill for your agents
  hush mcp                                  serve MCP over stdio
  hush daemon                               the per-user host every command uses (started for you)
  hush apps [QUERY]                         running apps, or apps matching QUERY
  hush open APP [--new] [--env NAME=VALUE]... [-- ARG...]
                                            open an app in the background (APP: name,
                                            bundle id or absolute .app path); if it takes
                                            the user's focus, Hush gives it back
  hush observe APP [--window W] [--focus REF] [--full] [--menus | --native]
  hush act APP [--window W] [--full] [--native] STEP...
                                            --native uses a running app, no pixel labels,
                                            one named button or checkbox click or set-exact
  hush plan APP --window W STEP...          verify each named step on one exact window
  hush timeline APP [--window W] EVENT...   events on a schedule; - reads them from stdin
  hush script APP SOURCE [--js]
  hush see APP [--window W] [--ref REF] [--width N] [--out FILE]
  hush controls APP [--window W] --out FILE  native controls and bounds in new JSON, no picture
  hush view APP [--window W] [--width N] [--out FILE.html]  the window with labeled controls
  hush view APP [--window W] [--width N] --json --out FILE  same data in a new JSON file
  hush record APP [--window W]              start recording the window (acts leave a cursor)
  hush record APP --stop [--label L] [--out FILE.mp4] [--captions]
  hush test FILE|FOLDER... [--record] [--repeat N] [--report] [--out DIR]
                                            run .hush test files, each in a fresh session;
                                            --report writes junit.xml and report.html to DIR
  HUSH_SESSION=NAME hush end-session          release a named shell session and its saved values
  hush workflows [DIR]                     list .hush files and their parameters
  hush run FILE.hush [NAME=VALUE ...]      replay a saved workflow
  hush save APP FILE                        write what was done in APP as a test file

steps: ";

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() || args[0] == "-h" || args[0] == "--help" || args[0] == "help" {
        println!(
            "{USAGE}{}\n\nplan: {}\n\ntimeline: {}",
            hush_core::step::SYNTAX,
            hush_core::plan::SYNTAX,
            hush_core::timeline::SYNTAX
        );
        return ExitCode::SUCCESS;
    }
    if args[0] == "-V" || args[0] == "--version" {
        println!("hush {}", env!("CARGO_PKG_VERSION"));
        return ExitCode::SUCCESS;
    }
    if args[0] == "workflows" {
        let path = args.get(1).map_or(".", String::as_str);
        return match workflows::list(std::path::Path::new(path)) {
            Ok(text) => {
                print!("{text}");
                ExitCode::SUCCESS
            }
            Err(error) => {
                eprintln!("hush: {error}");
                ExitCode::FAILURE
            }
        };
    }
    if args[0] == "setup" {
        return match setup::run(&args[1..]) {
            Ok((text, ready)) => {
                print!("{text}");
                if ready {
                    ExitCode::SUCCESS
                } else {
                    ExitCode::FAILURE
                }
            }
            Err(message) => {
                eprintln!("hush: {message}");
                ExitCode::FAILURE
            }
        };
    }
    #[cfg(target_os = "macos")]
    if args[0] == "hover-marker" {
        let Ok(window_id) = args.get(1).map(|id| id.parse()).transpose() else {
            return ExitCode::FAILURE;
        };
        let Some((window, tag)) = hush_macos::hover_marker(window_id) else {
            return ExitCode::FAILURE;
        };
        println!("{window} {tag}");
        return ExitCode::SUCCESS;
    }
    // Not in the usage: Hush starts it to hold the lane display (see
    // `hush-macos/src/lane/helper.rs`).
    #[cfg(target_os = "macos")]
    if args[0] == "lane-display" {
        return match hush_macos::serve_lane_display() {
            Ok(()) => ExitCode::SUCCESS,
            Err(error) => {
                eprintln!("{error}");
                ExitCode::FAILURE
            }
        };
    }
    if matches!(args[0].as_str(), "mcp" | "daemon") {
        // Before any thread starts, so every thread inherits the mask.
        signals::clean_up_on_exit(args[0] == "daemon");
    }
    let args = match cli::prepare(&args, io::stdin()) {
        Ok(args) => args,
        Err(message) => {
            eprintln!("hush: {message}");
            return ExitCode::FAILURE;
        }
    };
    let alone = std::env::var_os("HUSH_NO_DAEMON").is_some();
    if args[0] == "mcp"
        && !alone
        && let Some(piped) = daemon::pipe_mcp()
    {
        return match piped {
            Ok(()) => ExitCode::SUCCESS,
            Err(error) => {
                eprintln!("hush: the connection to the Hush host broke: {error}");
                ExitCode::FAILURE
            }
        };
    }
    if args[0] == "daemon" {
        let served = platform::platform().and_then(host::serve);
        return match served {
            Ok(()) => ExitCode::SUCCESS,
            Err(message) => {
                eprintln!("hush: {message}");
                ExitCode::FAILURE
            }
        };
    }
    let in_daemon = match args[0].as_str() {
        "mcp" => None,
        _ if alone => None,
        _ => daemon::request(&args),
    };
    let result = match in_daemon {
        Some(result) => result,
        None if args[0] == "end-session"
            || (args[0] != "mcp" && std::env::var_os("HUSH_SESSION").is_some()) =>
        {
            Err("named sessions require a running Hush host".into())
        }
        None => match platform::platform() {
            Ok(platform) => run(Engine::new(platform), &args),
            Err(message) => Err(message),
        },
    };
    match result {
        Ok(text) => {
            let _ = io::stdout().write_all(text.as_bytes());
            ExitCode::SUCCESS
        }
        Err(message) => {
            eprintln!("hush: {message}");
            ExitCode::FAILURE
        }
    }
}

fn run<P: hush_core::Platform>(mut engine: Engine<P>, args: &[String]) -> Result<String, String> {
    engine.set_limits(limits::load()?);
    match args[0].as_str() {
        "mcp" => {
            let stdin = io::stdin();
            hush_mcp::serve(&mut engine, stdin.lock(), io::stdout().lock())
                .map(|()| String::new())
                .map_err(|e| e.to_string())
        }
        _ => cli::command(&mut engine, args),
    }
}
