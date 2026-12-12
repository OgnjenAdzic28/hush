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

use hush_core::Result;

use super::{holds, lock, park, send_back, state};
use crate::ax::Element;

/// How long after the last step a borrowed window stays in the lane. Long
/// enough that an agent thinking between steps keeps it (making the lane
/// display again takes about a second), short enough that the display,
/// which stops Hot Corners while it exists (#206), goes soon after the work.
const IDLE: Duration = Duration::from_secs(90);

/// Borrowed windows, each with its app and when it was last used.
static BORROWED: Mutex<Vec<(i32, Element, Instant)>> = Mutex::new(Vec::new());

/// Moves `window` of the user's app `pid` into the lane until the user
/// switches to the app or `IDLE` passes with no step on it.
pub(crate) fn borrow(
    pid: i32,
    window: &Element,
    others: impl FnOnce() -> Result<Vec<Element>>,
) -> Result<()> {
    park(pid, window, others)?;
    let mut borrowed = lock(&BORROWED);
    let first = borrowed.is_empty();
    borrowed.push((pid, window.clone(), Instant::now()));
    drop(borrowed);
    if first {
        thread::spawn(give_back_when_idle);
    }
    Ok(())
}

/// A step is running on `window` of `pid`: what was borrowed from that app
/// stays in the lane for another `IDLE` (a hidden app comes whole, so a
/// step on any of its windows keeps all of them). True when the window is
/// in the lane.
pub(crate) fn used(pid: i32, window: &Element) -> bool {
    for entry in lock(&BORROWED).iter_mut().filter(|(p, _, _)| *p == pid) {
        entry.2 = Instant::now();
    }
    holds(window)
}

/// Sends each borrowed window back once it has been idle, until none is left.
fn give_back_when_idle() {
    loop {
        // How often idle windows are looked for; a window goes back at most
        // this long after `IDLE`.
        thread::sleep(Duration::from_secs(1));
        let still_parked = |window: &Element| {
            state().is_ok_and(|lane| {
                lane.as_ref()
                    .is_some_and(|lane| lane.parked.iter().any(|p| &p.window == window))
            })
        };
        let idle: Vec<(i32, Element)> = {
            let mut borrowed = lock(&BORROWED);
            // One the user switched to has gone back already.
            borrowed.retain(|(_, window, _)| still_parked(window));
            let (idle, kept) = borrowed
                .drain(..)
                .partition(|(_, _, last)| last.elapsed() >= IDLE);
            *borrowed = kept;
            if idle.is_empty() && borrowed.is_empty() {
                return;
            }
            idle.into_iter()
                .map(|(pid, window, _)| (pid, window))
                .collect()
        };
        for (pid, window) in idle {
            // A hidden app came whole (see `park`), so it goes back whole:
            // with any window of it left here, it would stay shown in the
            // lane, and the lane display would stay up.
            let whole_app = state()
                .is_ok_and(|lane| lane.as_ref().is_some_and(|lane| lane.hidden.contains(&pid)));
            let _ = send_back(|p| {
                if whole_app {
                    p.pid == pid
                } else {
                    p.window == window
                }
            });
        }
        if lock(&BORROWED).is_empty() {
            return;
        }
    }
}
