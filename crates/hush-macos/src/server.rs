//! The window server's list of windows: always current, in front-to-back
//! order, and covering every Space, unlike Accessibility's per-app list.

use hush_core::Rect;
use objc2_core_foundation::{CFArray, CFDictionary, CFRetained, CFString, CFType};
use objc2_core_graphics::{
    CGWindowListCopyWindowInfo, CGWindowListOption, kCGNullWindowID, kCGWindowAlpha,
    kCGWindowBounds, kCGWindowLayer, kCGWindowName, kCGWindowNumber, kCGWindowOwnerPID,
};

use crate::cf;

/// One normal (layer 0) window.
pub(crate) struct ServerWindow {
    pub(crate) id: u32,
    pub(crate) pid: i32,
    /// Top-left corner, in global screen points.
    pub(crate) x: f64,
    pub(crate) y: f64,
    pub(crate) width: f64,
    pub(crate) height: f64,
    /// Has a title. Untitled ones are mostly an app's helper surfaces.
    pub(crate) titled: bool,
    /// Drawn at full strength, so what is behind it doesn't show through.
    pub(crate) solid: bool,
}

impl ServerWindow {
    /// Status items, hidden panels and other helpers are tiny.
    pub(crate) fn is_document_sized(&self) -> bool {
        self.width >= 100.0 && self.height >= 60.0
    }

    pub(crate) fn frame(&self) -> Rect {
        Rect {
            x: self.x,
            y: self.y,
            w: self.width,
            h: self.height,
        }
    }
}

#[derive(Clone, Copy)]
pub(crate) enum Which {
    /// On screen on the current Space, front to back.
    OnScreen,
    /// On every Space, including minimized and off-screen windows.
    All,
}

pub(crate) fn windows(which: Which) -> Vec<ServerWindow> {
    list(which, |layer| layer == 0.0)
}

/// Query one ID, including panels outside the normal window layer.
pub(crate) fn owner(id: u32) -> Option<i32> {
    let list = CGWindowListCopyWindowInfo(CGWindowListOption::OptionIncludingWindow, id)?;
    // SAFETY: CGWindowListCopyWindowInfo returns dictionaries with CFString keys.
    let list: CFRetained<CFArray<CFDictionary<CFString, CFType>>> =
        unsafe { CFRetained::cast_unchecked(list) };
    let window = list.iter().next()?;
    // SAFETY: these keys are CoreGraphics constants.
    let (number, pid) = unsafe { (kCGWindowNumber, kCGWindowOwnerPID) };
    if window.get(number).and_then(|n| cf::number(&n))? != f64::from(id) {
        return None;
    }
    window
        .get(pid)
        .and_then(|n| cf::number(&n))
        .map(|n| n as i32)
}

/// The app whose window is frontmost at `(x, y)` (global, top-left origin),
/// counting the Dock's (layer 20) along with normal windows.
pub(crate) fn owner_at(x: f64, y: f64) -> Option<i32> {
    list(Which::OnScreen, |layer| (0.0..=20.0).contains(&layer))
        .into_iter()
        .find(|w| x >= w.x && x < w.x + w.width && y >= w.y && y < w.y + w.height)
        .map(|w| w.pid)
}

fn list(which: Which, keep_layer: impl Fn(f64) -> bool) -> Vec<ServerWindow> {
    let options = match which {
        Which::OnScreen => {
            CGWindowListOption::OptionOnScreenOnly | CGWindowListOption::ExcludeDesktopElements
        }
        Which::All => CGWindowListOption::OptionAll,
    };
    let Some(list) = CGWindowListCopyWindowInfo(options, kCGNullWindowID) else {
        return Vec::new();
    };
    // SAFETY: CGWindowListCopyWindowInfo returns an array of dictionaries
    // mapping CFString keys to CF values.
    let list: CFRetained<CFArray<CFDictionary<CFString, CFType>>> =
        unsafe { CFRetained::cast_unchecked(list) };
    // SAFETY: framework constants that are always set.
    let (pid_key, layer_key, number_key, bounds_key, name_key, alpha_key) = unsafe {
        (
            kCGWindowOwnerPID,
            kCGWindowLayer,
            kCGWindowNumber,
            kCGWindowBounds,
            kCGWindowName,
            kCGWindowAlpha,
        )
    };
    list.iter()
        .filter_map(|window| {
            let number = |key: &CFString| window.get(key).and_then(|v| cf::number(&v));
            if !keep_layer(number(layer_key)?) {
                return None;
            }
            let bounds = window.get(bounds_key)?;
            let bounds = bounds.downcast_ref::<CFDictionary>()?;
            // SAFETY: the bounds dictionary maps CFString keys to numbers.
            let bounds: &CFDictionary<CFString, CFType> = unsafe { bounds.cast_unchecked() };
            let side = |name: &str| {
                bounds
                    .get(&cf::cfstr(name))
                    .and_then(|v| cf::number(&v))
                    .unwrap_or(0.0)
            };
            Some(ServerWindow {
                id: number(number_key)? as u32,
                pid: number(pid_key)? as i32,
                x: side("X"),
                y: side("Y"),
                width: side("Width"),
                height: side("Height"),
                titled: window
                    .get(name_key)
                    .and_then(|v| cf::string(&v))
                    .is_some_and(|name| !name.is_empty()),
                solid: number(alpha_key).is_none_or(|alpha| alpha >= 1.0),
            })
        })
        .collect()
}

/// Whether the user can see none of window `id`: it is on screen on the
/// current Space, and solid windows in front of it cover every part of it
/// that is on one of `screens`.
///
/// Chromium stops drawing a page whose window is covered like this (the
/// page's `visibilityState` goes to `hidden`), and a page that isn't drawing
/// holds scrolling, presses through Accessibility and what keys change until
/// it draws again (measured with Electron 43 on macOS 27.2: a wheel event
/// and an `AXPress` posted to a covered window arrived only after the next
/// time its app was made active).
///
/// A window with a clear background counts as solid here, since the window
/// server doesn't say what a window draws; a window behind one would be
/// taken for covered while it shows through.
pub(crate) fn covered(id: u32, screens: &[Rect]) -> bool {
    let list = windows(Which::OnScreen);
    let Some(at) = list.iter().position(|w| w.id == id) else {
        return false;
    };
    let over: Vec<Rect> = list[..at]
        .iter()
        .filter(|w| w.solid)
        .map(ServerWindow::frame)
        .collect();
    list[at].frame().hidden_by(&over, screens)
}
