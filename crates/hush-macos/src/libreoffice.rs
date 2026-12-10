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
use std::sync::Mutex;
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

/// Why typing `text` now would destroy a formula, if it would: the sheet's
/// selected cell holds one and the text isn't a formula itself.
///
/// An outline shows a cell's result, not that it is computed, and an agent
/// that updated a count by hand replaced `=COUNTIF(…)` with `2`. While a
/// cell is selected, LibreOffice marks its input line focused and gives the
/// formula as its value. While a cell is being edited the formula toolbar
/// swaps its function menu for Cancel and Accept buttons, so typing the
/// rest of a formula passes.
pub(crate) fn formula_in_the_way(pid: i32, window: &Element, text: &str) -> Option<Error> {
    if text.trim_start().starts_with('=') || in_field(pid) {
        return None;
    }
    let (toolbar, line) = input_line(pid, window)?;
    if !flag(&line, "AXFocused") {
        return None;
    }
    let formula = line
        .string("AXValue")
        .filter(|value| value.starts_with('='))?;
    let editing = !toolbar
        .elements("AXChildren")
        .iter()
        .any(|item| role(item, "AXMenuButton"));
    (!editing).then(|| {
        Error::Failed(format!(
            "the selected cell holds a formula, {formula}, and typing would replace it with \
             plain text. Leave it to compute, or clear the cell first (key delete) to \
             replace it on purpose"
        ))
    })
}

/// How long the Name Box has to show the cell Hush just selected. It
/// showed it within one read; a sheet that hasn't by then isn't going to.
const CELL_SHOWS: Duration = Duration::from_millis(300);

/// Why `set` with `value` on `cell` would destroy a formula, if it would.
/// The cell must be selected already. Clearing a cell (an empty value) and
/// setting a formula pass; so does a cell the Name Box never came to show,
/// since then the input line can't be trusted to be this cell's.
pub(crate) fn formula_in_cell(
    pid: i32,
    window: &Element,
    cell: &Element,
    value: &str,
) -> Option<Error> {
    if value.is_empty() || value.trim_start().starts_with('=') {
        return None;
    }
    let (toolbar, line) = input_line(pid, window)?;
    let address = cell.string("AXTitle").filter(|title| !title.is_empty())?;
    let name_box = bare(&toolbar, "AXComboBox", IN_TOOLBAR)?;
    let deadline = Instant::now() + CELL_SHOWS;
    while name_box.string("AXValue").as_deref() != Some(address.as_str()) {
        if Instant::now() >= deadline {
            return None;
        }
        std::thread::yield_now();
    }
    let formula = line
        .string("AXValue")
        .filter(|shown| shown.starts_with('='))?;
    Some(Error::Failed(format!(
        "{address} holds a formula, {formula}, and this would replace it with plain text. \
         Leave it to compute, or clear it first (set it to \"\") to replace it on purpose"
    )))
}

/// Apps whose keyboard Hush last put in a text field (the Name Box), by
/// pid. The field doesn't report that focus until its window is key, so
/// Hush keeps track: keys typed there don't touch the selected cell.
static IN_FIELD: Mutex<Vec<i32>> = Mutex::new(Vec::new());

/// Notes where the keyboard goes after an operation: into a field when Hush
/// focused one, and back to the sheet after anything but typing inside it.
/// A tab or a newline typed in the field leaves it.
pub(crate) fn keyboard_moved(pid: i32, into_field: bool) {
    let mut fields = IN_FIELD
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    fields.retain(|&other| other != pid);
    if into_field {
        fields.push(pid);
    }
}

pub(crate) fn in_field(pid: i32) -> bool {
    IN_FIELD
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
        .contains(&pid)
}

/// The formula toolbar and input line of each spreadsheet window found so
/// far, by pid: looking for them reads every toolbar (about 25 ms), and
/// typing happens often.
static INPUT_LINES: Mutex<Vec<(i32, Element, Element, Element)>> = Mutex::new(Vec::new());

/// The window's formula toolbar and its input line, told by its place and
/// not by its name, which is translated: the one text in a toolbar that
/// isn't inside a combo box.
fn input_line(pid: i32, window: &Element) -> Option<(Element, Element)> {
    let mut known = INPUT_LINES
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    known
        .retain(|(owner, of, _, line)| *owner != pid || (of == window && role(line, "AXTextArea")));
    if let Some((_, _, toolbar, line)) = known
        .iter()
        .find(|(owner, of, _, _)| *owner == pid && of == window)
    {
        return Some((toolbar.clone(), line.clone()));
    }
    let (toolbar, line) = under(window, "AXToolbar", DEEP)
        .into_iter()
        .find_map(|toolbar| bare(&toolbar, "AXTextArea", IN_TOOLBAR).map(|line| (toolbar, line)))?;
    known.push((pid, window.clone(), toolbar.clone(), line.clone()));
    Some((toolbar, line))
}

/// How far below the window toolbars are looked for: they sit three unnamed
/// groups down.
const DEEP: usize = 5;

/// The elements with role `wanted` under `root`, at most `depth` levels
/// down, without going into toolbars or tables: their hundreds of buttons
/// and cells hold neither.
fn under(root: &Element, wanted: &str, depth: usize) -> Vec<Element> {
    let mut found = Vec::new();
    if depth == 0 {
        return found;
    }
    for child in root.elements("AXChildren") {
        let kind = child.string("AXRole").unwrap_or_default();
        if kind == wanted {
            found.push(child);
        } else if !matches!(kind.as_str(), "AXToolbar" | "AXTable") {
            found.extend(under(&child, wanted, depth - 1));
        }
    }
    found
}

/// How far inside a toolbar the input line is looked for: it sits five
/// unnamed groups down (LibreOffice 26.8).
const IN_TOOLBAR: usize = 7;

/// The first element with role `wanted` under `root`, looking through
/// groups only: a text area found this way is one no combo box holds.
fn bare(root: &Element, wanted: &str, depth: usize) -> Option<Element> {
    if depth == 0 {
        return None;
    }
    root.elements("AXChildren").into_iter().find_map(|child| {
        let kind = child.string("AXRole").unwrap_or_default();
        if kind == wanted {
            Some(child)
        } else if kind == "AXGroup" {
            bare(&child, wanted, depth - 1)
        } else {
            None
        }
    })
}

fn role(element: &Element, wanted: &str) -> bool {
    element.string("AXRole").as_deref() == Some(wanted)
}

fn flag(element: &Element, attribute: &str) -> bool {
    element
        .value(attribute)
        .ok()
        .and_then(|value| cf::boolean(&value))
        .unwrap_or(false)
}
