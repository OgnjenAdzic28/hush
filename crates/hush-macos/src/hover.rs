//! AppKit registers the view for mouse moves on entry to its window's
//! structural tracking region. The view's own tracking number won't do.
use std::cell::Cell;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use hush_core::AppInfo;

use crate::{lane, private, workspace};

struct Marker {
    window: u32,
    region: u64,
}

fn measure() -> Option<Marker> {
    // Each measurement needs a connection with no prior tracking regions.
    let mut child = Command::new(lane::program()?)
        .arg("hover-marker")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .ok()?;
    if !lane::wait(Duration::from_secs(1), || {
        matches!(child.try_wait(), Ok(Some(_)))
    }) {
        let _ = child.kill();
        let _ = child.wait();
        return None;
    }
    let output = child.wait_with_output().ok()?;
    if !output.status.success() {
        return None;
    }
    let (window, region) = std::str::from_utf8(&output.stdout)
        .ok()?
        .trim()
        .split_once(' ')?;
    Some(Marker {
        window: window.parse().ok()?,
        region: region.parse().ok()?,
    })
}

struct Launch {
    path: PathBuf,
    start: Instant,
    before: Marker,
}

// Engine::open lists windows on the launching request's thread. Concurrent
// opens must never consume each other's measurements.
thread_local! {
    static OPEN: Cell<Option<Launch>> = const {Cell::new(None)};
}
static REGIONS: Mutex<Vec<(i32, u32, u64)>> = Mutex::new(Vec::new());

fn path(app: &AppInfo) -> Option<PathBuf> {
    std::fs::canonicalize(app.path.as_ref()?).ok()
}

pub(crate) fn starting(app: &AppInfo) {
    OPEN.set(None);
    if !crate::serves_main_thread() || private::macos_major() != 27 {
        return;
    }
    // A new display creates its own windows. Wait for it before sampling.
    if let Some(path) = path(app)
        && lane::bounds().is_ok()
        && let Some(before) = baseline()
    {
        OPEN.set(Some(Launch {
            path,
            start: Instant::now(),
            before,
        }));
    }
}

// A fresh WindowServer connection reserves this many IDs on first use.
const BLOCK: u64 = 1000;

// On a cold display the other apps may still be installing their tracking
// regions after it comes online. Require two adjacent samples with no
// intervening allocations. Never wait indefinitely on a busy desktop.
fn baseline() -> Option<Marker> {
    let start = Instant::now();
    let mut prev = measure()?;
    for _ in 0..3 {
        if start.elapsed() >= Duration::from_millis(500) {
            return None;
        }
        let next = measure()?;
        if prev.window != 0
            && prev.region != 0
            && prev.window.checked_add(1)? == next.window
            && prev.region.checked_add(BLOCK)? == next.region
        {
            return Some(next);
        }
        prev = next;
    }
    None
}

fn first_region(before: Marker, window: u32, after: Marker) -> Option<u64> {
    // Measured on macOS 27.2. Each new connection reserves a block on first
    // use. Between marker starts there must be exactly two blocks (the
    // first marker and the app), plus at most one window ordering record.
    // AppKit may create unordered windows for menus after the first window.

    let delta = after.region.checked_sub(before.region)?;
    if before.window == 0
        || before.region == 0
        || before.window.checked_add(1)? != window
        || after.window <= window
        || !(2 * BLOCK..=2 * BLOCK + 1).contains(&delta)
    {
        return None;
    }
    before.region.checked_add(BLOCK)
}

pub(crate) fn opened(app: &AppInfo, pid: i32, single: Option<u64>) {
    let Some(launch) = OPEN.take() else { return };
    let Some(window) = single.and_then(|id| u32::try_from(id).ok()) else {
        return;
    };
    if pid <= 0
        || launch.start.elapsed() > Duration::from_secs(10)
        || path(app).as_ref() != Some(&launch.path)
        || launch.before.window.checked_add(1) != Some(window)
    {
        return;
    }
    if let Some(after) = measure()
        && let Some(region) = first_region(launch.before, window, after)
        && workspace::is_agents(pid)
        && let Ok(mut known) = REGIONS.lock()
    {
        known.retain(|&(owner, _, _)| owner != pid);
        known.push((pid, window, region));
    }
}

pub(crate) fn forget(pid: i32) {
    if let Ok(mut known) = REGIONS.lock() {
        known.retain(|&(owner, _, _)| owner != pid);
    }
}

pub(crate) fn region(pid: i32, window: u32) -> Option<u64> {
    if !workspace::is_agents(pid) {
        return None;
    }
    REGIONS
        .lock()
        .ok()?
        .iter()
        .find(|&&(p, w, _)| p == pid && w == window)
        .map(|entry| entry.2)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn marker(window: u32, region: u64) -> Marker {
        Marker { window, region }
    }

    #[test]
    fn first_window_with_or_without_an_unordered_menu() {
        for (after, delta) in [(42, 2001), (43, 2000), (43, 2001)] {
            assert_eq!(
                first_region(marker(40, 7307), 41, marker(after, 7307 + delta)),
                Some(8307)
            );
        }
    }

    #[test]
    fn rejects_interleaved_launches_and_invalid_samples() {
        for delta in [0, 1000, 1999, 2002, 3000, 3001] {
            assert_eq!(
                first_region(marker(40, 7307), 41, marker(43, 7307 + delta)),
                None
            );
        }
        assert_eq!(first_region(marker(40, 7307), 42, marker(43, 9308)), None);
        assert_eq!(first_region(marker(40, 7307), 41, marker(41, 9308)), None);
        assert_eq!(
            first_region(marker(u32::MAX, 7307), 0, marker(1, 9308)),
            None
        );
        assert_eq!(
            first_region(marker(40, u64::MAX), 41, marker(42, 2000)),
            None
        );
    }
}
