//! Clicks in LibreOffice, which has no use for pointer events from Hush.
//!
//! A click posted to LibreOffice doesn't land where it was aimed. Checked
//! with LibreOffice 26.8 on macOS 27.2: clicks by position on a cell and on
//! a sheet tab did nothing, with or without the window key inside the app,
//! which fits its source placing a click at `NSEvent.mouseLocation`, the
//! real pointer, instead of at the event's point. Accessibility can't stand
//! in for the point either: on a second display LibreOffice's hit test
//! answered with the cell one row below (38 points off), and its elements
//! report frames far from where they are drawn. So a click by position is
//! refused, saying what works, and a click on a sheet tab, which offers no
//! Accessibility action at all, becomes the keys that walk to that sheet.

use std::ptr::{self, NonNull};
use std::time::{Duration, Instant};

use hush_core::{Error, Key, KeyCombo, Modifiers, NamedKey, Result};
use objc2_application_services::AXError;
use objc2_core_foundation::{CFArray, CFRetained, CFType};

use crate::act::{self, Target};
use crate::ax::Element;
use crate::{cf, keys};

/// How long the sheet has to show after the keys. LibreOffice 26.8 showed
/// it within 80 ms; a sheet that still isn't showing by then never will.
const SHEET_SHOWS: Duration = Duration::from_millis(500);

/// Why a click by position is refused.
pub(crate) fn no_click_by_position(target: &Target<'_>) -> Error {
    Error::Unsupported(format!(
        "{} places a click at the real pointer, not where it was aimed; use a step on a ref \
         (click, set, type, select), a menu or a key",
        target.app.name
    ))
}

/// Whether `element` is one of a spreadsheet's sheet tabs, which take no
/// press: `click` on its ref goes through [`show_sheet`] instead.
pub(crate) fn is_sheet_tab(element: &Element) -> bool {
    element.string("AXSubrole").as_deref() == Some("AXTabButton") && !has_action(element, "AXPress")
}

/// Shows the sheet of `tab` by walking there with the next-sheet and
/// previous-sheet keys, as far as the tab is from the one showing now.
pub(crate) fn show_sheet(target: &Target<'_>, app: &Element, tab: &Element) -> Result<()> {
    let unsupported = || {
        Error::Unsupported(
            "this tab takes no press; in a spreadsheet, key cmd+pagedown and cmd+pageup switch sheets"
                .into(),
        )
    };
    let tabs: Vec<Element> = tab
        .element("AXParent")
        .map(|group| group.elements("AXChildren"))
        .unwrap_or_default()
        .into_iter()
        .filter(|sibling| sibling.string("AXSubrole").as_deref() == Some("AXTabButton"))
        .collect();
    let wanted = tabs.iter().position(|t| t == tab).ok_or_else(unsupported)?;
    let showing = tabs.iter().position(selected).ok_or_else(unsupported)?;
    if wanted == showing {
        return Ok(());
    }
    let (key, steps) = if wanted > showing {
        (NamedKey::PageDown, wanted - showing)
    } else {
        (NamedKey::PageUp, showing - wanted)
    };
    let combo = KeyCombo {
        modifiers: Modifiers {
            cmd: true,
            ..Modifiers::default()
        },
        key: Key::Named(key),
    };
    let pid = target.pointer()?.pid;
    act::with_keys(target, app, || {
        keys::post_combo(pid, combo, u16::try_from(steps).unwrap_or(u16::MAX));
    })?;
    // The tab turns selected once its sheet shows.
    let deadline = Instant::now() + SHEET_SHOWS;
    loop {
        if selected(tab) {
            return Ok(());
        }
        if Instant::now() >= deadline {
            return Err(unsupported());
        }
        std::thread::yield_now();
    }
}

/// The tab of the sheet that is showing. Every tab's AXValue stays 0.
fn selected(tab: &Element) -> bool {
    tab.value("AXSelected")
        .ok()
        .and_then(|value| cf::boolean(&value))
        .unwrap_or(false)
}

fn has_action(element: &Element, action: &str) -> bool {
    let mut out: *const CFArray = ptr::null();
    // SAFETY: `out` is a valid out-pointer; on success it holds a +1 reference.
    let status = unsafe { element.raw().copy_action_names(NonNull::from(&mut out)) };
    let Some(array) = NonNull::new(out.cast_mut()).filter(|_| status == AXError::Success) else {
        return false;
    };
    // SAFETY: the copy rule gave us ownership; the array holds CFStrings.
    let names: CFRetained<CFArray<CFType>> = unsafe { CFRetained::from_raw(array.cast()) };
    names
        .iter()
        .any(|name| cf::string(&name).as_deref() == Some(action))
}
