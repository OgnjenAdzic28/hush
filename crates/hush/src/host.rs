//! The per-user Hush host: one process, one platform, many sessions.
//!
//! Each connection gets a thread. An MCP connection (`hush mcp` piping an
//! agent through) gets a session with its own engine, so its refs and diffs
//! are its own; every engine shares the one platform, so captures, the lane
//! and app watching happen in this process only. Shell commands share one
//! engine per app, so refs carry over from one command to the next and a long
//! command on one app (a timeline) doesn't hold up commands on another. The
//! main thread is kept for work that must run there (AppleScript).
//!
//! The host exits after `IDLE` with no connection open, sending the windows
//! it moved to the lane back.

use std::collections::HashMap;
use std::io::{BufReader, Write};
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex, PoisonError};
use std::thread;
use std::time::{Duration, Instant};

use hush_core::Platform;
use hush_engine::{Engine, Lease, Leases};
use serde_json::{Value, json};

use crate::{cli, daemon, limits};

/// How long the host waits with no connection open before exiting.
const IDLE: Duration = Duration::from_secs(600);

/// A platform every session thread can use at once.
pub(crate) trait Shared: Platform<Handle: Send> + Send + Sync + 'static {}
impl<P: Platform<Handle: Send> + Send + Sync + 'static> Shared for P {}

/// One session's engine, shared by the shell commands for one app.
type ShellEngine<P> = Mutex<Engine<Arc<P>>>;
type SharedEngine<P> = Arc<ShellEngine<P>>;

struct Host<P: Platform> {
    platform: Arc<P>,
    /// Shell commands share one engine per app and take turns on it.
    shell: Mutex<HashMap<String, SharedEngine<P>>>,
    named: Mutex<Sessions<ShellEngine<P>>>,
    build: String,
    path: PathBuf,
    /// Connections being served right now (open sessions included).
    open: AtomicUsize,
    /// When the last connection closed.
    last: Mutex<Instant>,
    /// A newer binary asked while sessions were open: exit once they close.
    outdated: AtomicBool,
    /// Which session is acting on which window.
    leases: Arc<Leases>,
    /// Shell commands and the tests they run are one agent's, as far as
    /// holding windows goes.
    shell_lease: Arc<Lease>,
}

/// Serves connections until idle. Doesn't return while serving: the main
/// thread goes to the main queue.
pub(crate) fn serve<P: Shared>(platform: P) -> Result<(), String> {
    let path = daemon::socket();
    let listener = match UnixListener::bind(&path) {
        Ok(listener) => listener,
        // A live host already answers there: nothing to do.
        Err(_) if UnixStream::connect(&path).is_ok() => return Ok(()),
        // A socket file left by a host that didn't exit cleanly.
        Err(_) => {
            std::fs::remove_file(&path).map_err(|e| e.to_string())?;
            UnixListener::bind(&path).map_err(|e| e.to_string())?
        }
    };
    let platform = Arc::new(platform);
    let leases = Arc::new(Leases::default());
    let host = Arc::new(Host {
        shell: Mutex::default(),
        named: Mutex::new(Sessions(HashMap::new())),
        platform,
        build: daemon::build(),
        path,
        open: AtomicUsize::new(0),
        last: Mutex::new(Instant::now()),
        outdated: AtomicBool::new(false),
        shell_lease: leases.holder("an agent using hush in a shell"),
        leases,
    });
    watch_idle(Arc::clone(&host));
    let accepting = thread::Builder::new()
        .name("hush-accept".into())
        .spawn(move || {
            for stream in listener.incoming() {
                let Ok(stream) = stream else { continue };
                host.open.fetch_add(1, Ordering::SeqCst);
                let session = Arc::clone(&host);
                let spawned = thread::Builder::new()
                    .name("hush-session".into())
                    .spawn(move || {
                        handle(&session, stream);
                        closed(&session);
                    });
                if spawned.is_err() {
                    // Out of threads: the stream closed with the closure.
                    closed(&host);
                }
            }
        })
        .map_err(|e| e.to_string())?;
    #[cfg(target_os = "macos")]
    {
        let _ = accepting;
        hush_macos::serve_main_thread()
    }
    #[cfg(not(target_os = "macos"))]
    {
        let _ = accepting.join();
        Ok(())
    }
}

/// Counts a connection as closed, and leaves if it was the last one open
/// and a newer binary is waiting.
fn closed<P: Platform>(host: &Host<P>) {
    *host.last.lock().unwrap_or_else(PoisonError::into_inner) = Instant::now();
    let left = host.open.fetch_sub(1, Ordering::SeqCst) - 1;
    if left == 0 && host.outdated.load(Ordering::SeqCst) {
        exit(&host.path);
    }
}

fn handle<P: Shared>(host: &Host<P>, stream: UnixStream) {
    let Ok(mut writer) = stream.try_clone() else {
        return;
    };
    let mut reader = BufReader::new(stream);
    let Some(request) = daemon::first_line(&mut reader) else {
        let _ = writeln!(writer, "{}", json!({ "ok": false, "text": "bad request" }));
        return;
    };
    if request["build"].as_str() != Some(host.build.as_str()) {
        // This connection is the only one open: make way for the newer
        // binary now. Otherwise serve it and leave once the sessions close.
        if host.open.load(Ordering::SeqCst) == 1 {
            let _ = writeln!(writer, "{}", json!({ "restart": true }));
            exit(&host.path);
        }
        host.outdated.store(true, Ordering::SeqCst);
    }
    if request["mcp"].as_bool() == Some(true) {
        if writeln!(writer, "{}", json!({ "ok": true })).is_err() {
            return;
        }
        let mut engine = Engine::new(Arc::clone(&host.platform));
        // Named by the client in its MCP initialize.
        engine.share_windows(host.leases.holder("another agent"));
        match limits::load() {
            Ok(limits) => engine.set_limits(limits),
            // The agent's first call gets the reason instead of an answer.
            Err(mistake) => engine.set_limits(hush_core::Limits::nothing(mistake)),
        }
        let _ = hush_mcp::serve(&mut engine, reader, writer);
        return;
    }
    let args: Vec<String> = request["args"]
        .as_array()
        .map(|a| {
            a.iter()
                .filter_map(Value::as_str)
                .map(String::from)
                .collect()
        })
        .unwrap_or_default();
    // A test runs in a session of its own, so it neither sees nor disturbs
    // the refs and diffs of the shell commands.
    let result = limits::load().and_then(|limits| {
        let name = request["session"].as_str();
        let end = args.first().is_some_and(|s| s == "end-session");
        let engine = if let Some(name) = name {
            let mut sessions = host.named.lock().unwrap_or_else(PoisonError::into_inner);
            if end {
                sessions.end(name)?;
                return Ok(String::new());
            }
            let lease = || host.leases.holder(&format!("shell session {name}"));
            sessions.get(name, || fresh(host, lease()))?
        } else if end {
            return Err("set HUSH_SESSION to the session to end".into());
        } else if args
            .first()
            .is_some_and(|s| matches!(s.as_str(), "test" | "run"))
        {
            fresh(host, Arc::clone(&host.shell_lease))
        } else {
            shell_engine(host, &args)
        };
        let mut engine = engine.lock().unwrap_or_else(PoisonError::into_inner);
        // Serialize named tests with commands from the same session.
        let mut test;
        let selected = if name.is_some()
            && args
                .first()
                .is_some_and(|s| matches!(s.as_str(), "test" | "run"))
        {
            test = engine.for_test();
            &mut test
        } else {
            &mut *engine
        };
        selected.set_limits(limits);
        cli::command(selected, &args)
    });
    let reply = match result {
        Ok(text) => json!({ "ok": true, "text": text }),
        Err(text) => json!({ "ok": false, "text": text }),
    };
    let _ = writeln!(writer, "{reply}");
}

/// The shell engine for the app a command names (`apps` names none).
fn shell_engine<P: Shared>(host: &Host<P>, args: &[String]) -> SharedEngine<P> {
    let app = match args.first().map(String::as_str) {
        Some("apps") | None => String::new(),
        _ => args.get(1).map(|a| a.to_lowercase()).unwrap_or_default(),
    };
    let mut engines = host.shell.lock().unwrap_or_else(PoisonError::into_inner);
    Arc::clone(engines.entry(app).or_insert_with(|| {
        let mut engine = Engine::new(Arc::clone(&host.platform));
        engine.share_windows(Arc::clone(&host.shell_lease));
        Arc::new(Mutex::new(engine))
    }))
}

/// Exits once no connection was open for `IDLE`.
fn watch_idle<P: Shared>(host: Arc<Host<P>>) {
    thread::spawn(move || {
        loop {
            // A coarse timer: idleness is measured in minutes.
            thread::sleep(Duration::from_secs(5));
            let idle = host
                .last
                .lock()
                .unwrap_or_else(PoisonError::into_inner)
                .elapsed();
            if host.open.load(Ordering::SeqCst) == 0 && idle >= IDLE {
                exit(&host.path);
            }
        }
    });
}

/// Leaves for good: frees the socket and sends the lane's windows back
/// before the lane display goes away with the process.
fn exit(path: &PathBuf) -> ! {
    let _ = std::fs::remove_file(path);
    #[cfg(target_os = "macos")]
    hush_macos::release_lane();
    std::process::exit(0)
}

fn fresh<P: Shared>(host: &Host<P>, lease: Arc<Lease>) -> SharedEngine<P> {
    let mut engine = Engine::new(Arc::clone(&host.platform));
    engine.share_windows(lease);
    Arc::new(Mutex::new(engine))
}

// Each named session, like an MCP connection, shares one engine across apps.
// Bound abandoned sessions even on a host that never goes idle.
struct Sessions<T>(HashMap<String, Arc<T>>);
impl<T> Sessions<T> {
    fn get(&mut self, name: &str, create: impl FnOnce() -> Arc<T>) -> Result<Arc<T>, String> {
        if name.is_empty()
            || name.len() > 64
            || !name
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"-_.".contains(&b))
        {
            return Err(
                "HUSH_SESSION needs 1 to 64 letters, digits, dots, dashes or underscores".into(),
            );
        }
        if let Some(engine) = self.0.get(name) {
            return Ok(Arc::clone(engine));
        }
        if self.0.len() >= 64 {
            return Err("too many named sessions, use hush end-session".into());
        }
        let engine = create();
        self.0.insert(name.into(), Arc::clone(&engine));
        Ok(engine)
    }
    fn end(&mut self, name: &str) -> Result<(), String> {
        if self
            .0
            .get(name)
            .is_some_and(|engine| Arc::strong_count(engine) > 1)
        {
            return Err("session is busy".into());
        }
        self.0.remove(name);
        Ok(())
    }
}

#[test]
fn shell_values_stay_in_one_session_until_released() {
    let mut sessions = Sessions(HashMap::new());
    let a = sessions.get("invoice-1", || Arc::new(42)).unwrap();
    assert_eq!(*sessions.get("invoice-1", || panic!()).unwrap(), 42);
    assert_eq!(*sessions.get("invoice-2", || Arc::new(7)).unwrap(), 7);
    assert!(sessions.end("invoice-1").is_err());
    drop(a);
    sessions.end("invoice-1").unwrap();
    assert_eq!(*sessions.get("invoice-1", || Arc::new(0)).unwrap(), 0);
    assert!(sessions.get("", || unreachable!()).is_err());
}
