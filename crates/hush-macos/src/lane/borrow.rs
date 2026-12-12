//! A window of the user's that they can't see, in the lane for as long as an
//! agent works on it.
//!
//! Some apps only half work while the user can't see their window. Chromium
//! and Electron stop drawing a page whose window is covered, and a page that
//! isn't drawing holds scrolling, Accessibility presses and what keys change
//! until it draws again (see `server::covered`); a hidden app ignores the
//! pointer. On the lane display the window is uncovered and shown, so every
//! step works, and since the user couldn't see it where it was, they don't
//! see it leave.
//!
//! It goes back the moment the user switches to its app (`user_switched_to`
//! sends every window of the app back), and by itself once no step has run
//! on it for `IDLE`, behind the windows that covered it. Steps on it while
//! the user looks at it run where it is.

use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use hush_core::{Error, Result};
use objc2_core_foundation::CGPoint;

use super::place::{inside, is_minimized, position, set_position, size};
use super::{LIMIT, Parked, bounds, holds, lock, made, park, send_back, state, wait};
use crate::act;
use crate::ax::Element;

/// How long after the last step a borrowed window stays in the lane. Long
/// enough that an agent thinking between steps keeps it (making the lane
/// display again takes about a second), short enough that the display,
/// which stops Hot Corners while it exists (#206), goes soon after the work.
const IDLE: Duration = Duration::from_secs(90);

/// How long after a give-back that failed the next one is tried. Given up
/// on after one try, a window stayed in the lane until its app was switched
/// to or the host ended: T3 Code's, borrowed by a read, was still there two
/// minutes later (why the first try didn't take wasn't caught; an app too
/// busy to answer Accessibility in time is one way).
const RETRY: Duration = Duration::from_secs(5);

/// Borrowed windows, each with its app and when it is due back.
static BORROWED: Mutex<Vec<(i32, Element, Instant)>> = Mutex::new(Vec::new());

/// Moves `window` of the user's app `pid` into the lane until the user
/// switches to the app or `IDLE` passes with no step on it.
pub(crate) fn borrow(
    pid: i32,
    window: &Element,
    others: impl FnOnce() -> Result<Vec<Element>>,
) -> Result<()> {
    let parked = park(pid, window, others);
    // Tracked even when the move reported a failure: `park` lists the
    // window before it moves it, and a window that got there late would
    // otherwise never be given back.
    if is_parked(window) {
        track(pid, window);
    }
    parked
}

/// The focused window of `pid` changed. When the user is in the app and
/// went to a window that is borrowed (Cmd-` or the Window menu reach one in
/// the lane like any other), it comes back at once: they asked for it, and
/// their typing would otherwise go to a window they can't see.
///
/// Only while the app is in front. Hush's own steps make a lane window key
/// inside an app that isn't (`SyntheticFocus`), and that is not the user.
pub(crate) fn window_focused(pid: i32) {
    if crate::private::front_pid() != Some(pid) {
        return;
    }
    let Some(focused) = Element::application(pid).element("AXFocusedWindow") else {
        return;
    };
    if !lock(&BORROWED).iter().any(|(_, w, _)| w == &focused) {
        return;
    }
    // Off the observer thread: sending back waits on the app.
    thread::spawn(move || {
        let _ = send_back(|p| p.window == focused);
    });
}

/// Has `window` given back once it has been idle.
fn track(pid: i32, window: &Element) {
    let mut borrowed = lock(&BORROWED);
    let first = borrowed.is_empty();
    let due = Instant::now() + IDLE;
    // Once: borrowed again after its app moved it out, a window with two
    // entries had its failed give-back tried every second.
    match borrowed.iter_mut().find(|(_, w, _)| w == window) {
        Some(entry) => entry.2 = due,
        None => borrowed.push((pid, window.clone(), due)),
    }
    drop(borrowed);
    if first {
        thread::spawn(give_back_when_idle);
    }
}

/// Shows the minimized `window` of `pid` in the lane, until the user
/// switches to its app or `IDLE` passes with no step on it; then it is
/// minimized again and put back where it was.
///
/// A minimized window draws nothing and takes no input. It is moved while
/// still minimized (a minimized window takes a new place), so that when it
/// comes out of the Dock it appears in the lane and never on the user's
/// screen. macOS draws its animation between the Dock and the lane; that
/// much shows.
pub(crate) fn show(pid: i32, window: &Element) -> Result<()> {
    let bounds = bounds()?;
    let from = position(window)
        .ok_or_else(|| Error::Failed("couldn't read where the window is".into()))?;
    let at = CGPoint {
        x: bounds.x + 40.0,
        y: bounds.y + 40.0,
    };
    {
        let mut lane = state()?;
        let lane = made(&mut lane, bounds)?;
        if !lane.parked.iter().any(|p| &p.window == window) {
            lane.parked.push(Parked {
                pid,
                window: window.clone(),
                from,
                size: size(window),
                own: false,
                minimized: true,
            });
        }
    }
    // Shown only once it reports its place in the lane: restored from
    // anywhere else, it would come out onto the user's screen.
    let moved = set_position(window, at).is_ok() && wait(LIMIT, || inside(window, bounds));
    let shown = moved
        && act::set_bool(window, "AXMinimized", false).is_ok()
        && wait(LIMIT, || !is_minimized(window) && inside(window, bounds));
    if shown {
        track(pid, window);
        return Ok(());
    }
    // As it was: minimized, at its old place, and not the lane's any more.
    if !is_minimized(window) {
        let _ = act::set_bool(window, "AXMinimized", true);
        wait(LIMIT, || is_minimized(window));
    }
    let _ = set_position(window, from);
    if let Ok(mut lane) = state()
        && let Some(lane) = lane.as_mut()
    {
        lane.parked.retain(|p| &p.window != window);
    }
    super::close_if_empty(bounds, &[]);
    Err(Error::Failed(
        "the minimized window couldn't be shown in the lane".into(),
    ))
}

/// A step is running on `window` of `pid`: what was borrowed from that app
/// stays in the lane for another `IDLE` (a hidden app comes whole, so a
/// step on any of its windows keeps all of them). True when the window is
/// in the lane.
pub(crate) fn used(pid: i32, window: &Element) -> bool {
    for entry in lock(&BORROWED).iter_mut().filter(|(p, _, _)| *p == pid) {
        entry.2 = Instant::now() + IDLE;
    }
    holds(window)
}

/// Whether the lane lists `window` as parked.
fn is_parked(window: &Element) -> bool {
    state().is_ok_and(|lane| {
        lane.as_ref()
            .is_some_and(|lane| lane.parked.iter().any(|p| &p.window == window))
    })
}

/// Sends each borrowed window back once it is due, until none is left.
fn give_back_when_idle() {
    loop {
        // How often due windows are looked for; a window goes back at most
        // this long after it is due.
        thread::sleep(Duration::from_secs(1));
        let due: Vec<(i32, Element)> = {
            let mut borrowed = lock(&BORROWED);
            // One the user switched to has gone back already.
            borrowed.retain(|(_, window, _)| is_parked(window));
            if borrowed.is_empty() {
                return;
            }
            let now = Instant::now();
            borrowed
                .iter()
                .filter(|(_, _, due)| *due <= now)
                .map(|(pid, window, _)| (*pid, window.clone()))
                .collect()
        };
        for (pid, window) in due {
            // A hidden app came whole (see `park`), so it goes back whole:
            // with any window of it left here, it would stay shown in the
            // lane, and the lane display would stay up.
            let whole_app = state()
                .is_ok_and(|lane| lane.as_ref().is_some_and(|lane| lane.hidden.contains(&pid)));
            let sent = send_back(|p| {
                if whole_app {
                    p.pid == pid
                } else {
                    p.window == window
                }
            });
            let mut borrowed = lock(&BORROWED);
            if sent.is_ok() {
                borrowed.retain(|(_, w, _)| w != &window);
            } else if let Some(entry) = borrowed.iter_mut().find(|(_, w, _)| w == &window) {
                entry.2 = Instant::now() + RETRY;
            }
        }
    }
}
