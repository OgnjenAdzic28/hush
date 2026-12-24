//! AppKit registers the view for mouse moves on entry to its window's
//! structural tracking region. The view's own tracking number won't do.
mod store;

use dispatch2::{DispatchQueue, DispatchQueueGlobalPriority, GlobalQueueIdentifier};
use std::cell::Cell;
use std::fs::File;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::Arc;
use std::time::{Duration, Instant, SystemTime};

use hush_core::AppInfo;

use crate::{lane, private, workspace};

struct Marker {
    window: u32,
    region: u64,
}

fn measure() -> Option<Marker> {
    sample(None)
}

fn sample(wait_for: Option<u32>) -> Option<Marker> {
    // Each measurement needs a connection with no prior tracking regions.
    let mut command = Command::new(lane::program()?);
    command.arg("hover-marker");
    if let Some(id) = wait_for {
        command.arg(id.to_string());
    }
    let mut child = command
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

// Keep watching slow starters, but never reserve the whole window discovery
// timeout for one client. A second launch may invalidate a late measurement,
// in which case first_region rejects the interleaved allocations.
const LIMIT: Duration = Duration::from_secs(10);
const RESERVATION: Duration = Duration::from_secs(2);
const CONTENTION: Duration = Duration::from_secs(3);

pub(crate) struct Launch {
    _lock: Arc<File>,
    path: PathBuf,
    start: Instant,
    sampled: SystemTime,
    before: Marker,
    middle: Option<Marker>,
    closing: Option<Marker>,
    early: Option<Marker>,
}

// Engine::open lists windows on the launching request's thread. Concurrent
// opens must never consume each other's measurements.
thread_local! {
    static OPEN: Cell<Option<Launch>> = const { Cell::new(None) };
}

fn path(app: &AppInfo) -> Option<PathBuf> {
    std::fs::canonicalize(app.path.as_ref()?).ok()
}

pub(crate) fn starting(app: &AppInfo) -> Option<Launch> {
    OPEN.set(None);
    if private::macos_major() != 27 {
        return None;
    }
    let path = path(app)?;
    let lock = Arc::new(store::launch_lock(CONTENTION)?);
    let weak = Arc::downgrade(&lock);
    let queue = DispatchQueue::global_queue(GlobalQueueIdentifier::Priority(
        DispatchQueueGlobalPriority::Default,
    ));
    // Start the lease before display setup and Launch Services. Closing the
    // file releases it earlier on every error path and on a normal launch.
    queue
        .after(RESERVATION.try_into().ok()?, move || {
            if let Some(file) = weak.upgrade() {
                let _ = file.unlock();
            }
        })
        .ok()?;
    // A new display creates its own windows. Wait for it before sampling.
    // A one-shot CLI observes the launch without setting up a display.
    if crate::serves_main_thread() {
        lane::bounds().ok()?;
    }
    let before = baseline()?;
    Some(Launch {
        _lock: lock,
        path,
        start: Instant::now(),
        sampled: SystemTime::now(),
        before,
        middle: None,
        closing: None,
        early: None,
    })
}

impl Launch {
    pub(crate) fn await_window(mut self) {
        // Launch Services can return either side of the first window.
        // Sample here too so we need a quiet interval only around the
        // window, not throughout launch and Accessibility discovery.
        self.middle = measure();
        // When no window appeared yet, start the closing helper now.
        // Waiting until after AX inspection left time for another app to
        // reserve a block of tracking IDs and invalidate both samples.
        if let Some(middle) = &self.middle
            && self.before.window.checked_add(1) == Some(middle.window)
            && let Some(next) = middle.window.checked_add(1)
        {
            self.closing = sample(Some(next));
            // Catch registration before menu setup and AX discovery can
            // introduce unrelated allocations into the interval.
            if let Some(close) = &self.closing
                && awaiting_registration(middle, next, close)
            {
                self.early = measure();
            }
        }
        OPEN.set(Some(self));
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

fn awaiting_registration(before: &Marker, window: u32, close: &Marker) -> bool {
    before.window.checked_add(1) == Some(window)
        && window.checked_add(1) == Some(close.window)
        && close.region.checked_sub(before.region) == Some(BLOCK)
}

// On macOS 27.2 the marker and the app must each have allocated a
// block. Ordering the window may consume one more ID.
fn registration(start: u64, end: u64) -> Option<u64> {
    let delta = end.checked_sub(start)?;
    if start == 0 || !(2 * BLOCK..=2 * BLOCK + 1).contains(&delta) {
        return None;
    }
    start.checked_add(BLOCK)
}

fn first_region(before: Marker, window: u32, after: Marker) -> Option<u64> {
    // AppKit may create unordered windows for menus after the first window.
    if before.window == 0 || before.window.checked_add(1)? != window || after.window <= window {
        return None;
    }
    registration(before.region, after.region)
}

fn around_window(
    before: Marker,
    middle: Marker,
    window: u32,
    same_app: impl Fn(u32) -> Option<bool>,
    closing: Option<Marker>,
    early: Option<Marker>,
    after: impl FnOnce() -> Option<Marker>,
) -> Option<u64> {
    if before.window == 0 || before.region == 0 {
        return None;
    }
    let (start, close) = if middle.window > window {
        (before, middle)
    } else {
        // Rebase only when no earlier window could belong to the target and
        // no other connection took a block. Bound lookups on a busy desktop.
        let first = before.window.checked_add(1)?;
        if middle.window.checked_add(1)? != window
            || middle.window.checked_sub(first)? > 8
            || !(BLOCK..2 * BLOCK).contains(&middle.region.checked_sub(before.region)?)
            || !(first..middle.window).all(|id| same_app(id) == Some(false))
        {
            return None;
        }
        let Some(close) = closing else {
            return first_region(middle, window, after()?);
        };
        (middle, close)
    };

    if !awaiting_registration(&start, window, &close) {
        return first_region(start, window, close);
    }
    // A slow app can still be setting up its unordered window at the
    // immediate sample. Advance the baseline only across our own marker,
    // with no intervening windows or allocations.
    let close = if let Some(early) = early {
        if early.window <= close.window {
            return None;
        }
        if let Some(region) = registration(close.region, early.region) {
            return Some(region);
        }
        if early.window != close.window.checked_add(1)?
            || early.region != close.region.checked_add(BLOCK)?
        {
            return None;
        }
        early
    } else {
        close
    };
    // Accessibility can now see the window. Check any windows created
    // during that longer interval before attributing a registration.
    let last = after()?;
    let first = close.window.checked_add(1)?;
    if last.window.checked_sub(first)? > 8
        || !(first..last.window).all(|id| same_app(id) == Some(true))
    {
        return None;
    }
    registration(close.region, last.region)
}

pub(crate) fn opened(app: &AppInfo, pid: i32, single: Option<u64>) {
    let Some(launch) = OPEN.take() else { return };
    let Some(window) = single.and_then(|id| u32::try_from(id).ok()) else {
        return;
    };
    if pid <= 0 || launch.start.elapsed() > LIMIT || path(app).as_ref() != Some(&launch.path) {
        return;
    }
    if let Some(middle) = launch.middle
        && let Some(region) = around_window(
            launch.before,
            middle,
            window,
            |id| {
                crate::server::owner(id)
                    .filter(|p| *p > 0)
                    .map(|p| p == pid)
            },
            launch.closing,
            launch.early,
            measure,
        )
        && (!crate::serves_main_thread() || workspace::is_agents(pid))
        && !app.frontmost
        && private::front_pid().is_some_and(|front| front != pid)
    {
        store::remember(pid, window, region, launch.sampled);
    }
}

pub(crate) fn forget(pid: i32) {
    store::forget(pid);
}

pub(crate) fn region(pid: i32, window: u32) -> Option<u64> {
    // Sharing an observed route never transfers ownership of the app. The
    // sender checks the current front process and held buttons again.
    if private::macos_major() != 27 || private::front_pid().is_none_or(|front| front == pid) {
        return None;
    }
    store::region(pid, window)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn marker(window: u32, region: u64) -> Marker {
        Marker { window, region }
    }

    #[test]
    fn measure_the_interval_containing_the_window() {
        let early = around_window(
            marker(4, 100),
            marker(6, 2101),
            5,
            |_| panic!("unexpected lookup"),
            None,
            None,
            || panic!("already measured"),
        );
        assert_eq!(early, Some(1100));
        let late = around_window(
            marker(4, 100),
            marker(5, 1114),
            6,
            |_| panic!("adjacent"),
            None,
            None,
            || Some(marker(7, 3115)),
        );
        assert_eq!(late, Some(2114));
    }

    #[test]
    fn a_window_can_exist_before_appkit_reserves_its_tracking_ids() {
        let check = |window, region, last, end| {
            around_window(
                marker(4, 100),
                marker(5, 1100),
                6,
                |_| Some(true),
                Some(marker(window, region)),
                None,
                || Some(marker(last, end)),
            )
        };
        assert_eq!(check(7, 2100, 8, 4100), Some(3100));
        assert_eq!(check(7, 2100, 9, 4101), Some(3100));
        // An intervening window or an extra allocation in either interval
        // means the registration cannot be attributed to this window.
        assert_eq!(check(8, 2100, 9, 4100), None);
        assert_eq!(check(7, 2101, 8, 4101), None);
        assert_eq!(check(7, 2100, 8, 5101), None);
        assert_eq!(check(7, 2100, 7, 4100), None);
    }

    #[test]
    fn immediate_registration_survives_later_menu_setup() {
        let region = around_window(
            marker(4, 100),
            marker(5, 1100),
            6,
            |_| Some(true),
            Some(marker(7, 2100)),
            Some(marker(9, 4101)),
            || panic!("already observed registration"),
        );
        assert_eq!(region, Some(3100));
    }

    #[test]
    fn a_delayed_registration_requires_a_quiet_immediate_sample() {
        let check = |early, last, owner| {
            around_window(
                marker(4, 100),
                marker(5, 1100),
                6,
                |_| owner,
                Some(marker(7, 2100)),
                Some(early),
                || last,
            )
        };
        assert_eq!(
            check(marker(8, 3100), Some(marker(9, 5101)), None),
            Some(4100)
        );
        assert_eq!(check(marker(9, 3100), Some(marker(10, 5101)), None), None);
        assert_eq!(check(marker(8, 3101), Some(marker(9, 5102)), None), None);
        assert_eq!(check(marker(8, 5100), Some(marker(9, 7101)), None), None);
        assert_eq!(check(marker(8, 3100), Some(marker(10, 5101)), None), None);
        assert_eq!(check(marker(8, 3100), Some(marker(9, 6101)), None), None);
    }

    #[test]
    fn the_first_sample_after_launch_can_already_bracket_an_unordered_window() {
        let check = |owner, last, end| {
            around_window(
                marker(4, 100),
                marker(6, 1100),
                5,
                |_| owner,
                None,
                None,
                || Some(marker(last, end)),
            )
        };
        assert_eq!(check(None, 7, 3100), Some(2100));
        assert_eq!(check(Some(true), 8, 3101), Some(2100));
        assert_eq!(check(None, 8, 3101), None);
        assert_eq!(check(Some(false), 8, 3101), None);
        assert_eq!(check(None, 7, 2100), None);
        assert_eq!(check(None, 7, 4100), None);
    }

    #[test]
    fn only_skip_confirmed_foreign_windows_before_the_new_marker() {
        let check = |middle, other: fn(u32) -> bool| {
            around_window(
                marker(7, 100),
                marker(10, middle),
                11,
                |id| Some(!other(id)),
                None,
                None,
                || Some(marker(12, middle + 2001)),
            )
        };
        let foreign: fn(u32) -> bool = |id| (8..=9).contains(&id);
        assert_eq!(check(1100, foreign), Some(2100));
        assert_eq!(check(1100, |id| id == 8), None);
        assert_eq!(check(2100, foreign), None);
        assert_eq!(check(1099, foreign), None);
        assert_eq!(
            around_window(
                marker(7, 100),
                marker(8, 1100),
                10,
                |_| Some(false),
                None,
                None,
                || Some(marker(11, 3101)),
            ),
            None
        );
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
