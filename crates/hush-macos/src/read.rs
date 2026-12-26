//! Reading one window's accessibility tree into a snapshot.
//!
//! Speed comes from doing less, not from going faster:
//! - one batched round trip per element (role, name, value, state, frame and
//!   children together), measured at about half the time of separate reads;
//! - nothing outside the visible part of the window is descended into, so a
//!   long web page or document costs what is on screen;
//! - tables and outlines read only their visible rows and count the rest;
//! - a hard element budget so one huge window can't stall a call.

use std::collections::HashSet;

use hush_core::{Actions, AppInfo, Node, Rect, Role, Snapshot, States, WindowInfo};
use objc2_core_foundation::{CFArray, CFRetained, CFString, CFType};

use crate::ax::{Element, Unresponsive, elements_of};
use crate::cf;
use crate::roles::{self, Mapped};

/// Elements read per window before the rest is only counted.
const BUDGET: usize = 2500;

const ATTRIBUTES: [&str; 13] = [
    "AXRole",
    "AXSubrole",
    "AXTitle",
    "AXDescription",
    "AXValue",
    "AXEnabled",
    "AXFocused",
    "AXPosition",
    "AXSize",
    "AXChildren",
    "AXSelected",
    "AXExpanded",
    "AXPlaceholderValue",
];

enum A {
    Role,
    Subrole,
    Title,
    Description,
    Value,
    Enabled,
    Focused,
    Position,
    Size,
    Children,
    Selected,
    Expanded,
    Placeholder,
}

pub(crate) fn window(
    app: &AppInfo,
    info: &WindowInfo,
    window: &Element,
    menus: Vec<String>,
) -> Result<Snapshot<Element>, Unresponsive> {
    match tree(app, info, window, menus.clone(), true)? {
        Some(snapshot) => Ok(snapshot),
        None => Ok(tree(app, info, window, menus, false)?
            .expect("a read without frames never finds them wrong")),
    }
}

/// Reads the tree, using frames to skip what's out of sight when `frames`.
/// `None` when a child of the window, or a child of a frameless wrapper
/// there, lies outside it: then the app's frames can't be trusted, so they
/// can't decide what is visible either.
///
/// Some apps report frames that don't match their windows: LibreOffice's
/// came out hundreds of points away once its window was in the lane, so
/// everything but the title bar was skipped as off screen. Without frames,
/// every element is read and none has a frame (steps use its actions).
fn tree(
    app: &AppInfo,
    info: &WindowInfo,
    window: &Element,
    menus: Vec<String>,
    frames: bool,
) -> Result<Option<Snapshot<Element>>, Unresponsive> {
    let names: Vec<CFRetained<CFString>> = ATTRIBUTES.iter().map(|a| cf::cfstr(a)).collect();
    let attributes = CFArray::from_retained_objects(&names);
    // The window may have moved since it was listed; its own frame, read
    // with the root element, is the origin for every other frame.
    let mut info = info.clone();
    let mut origin = (info.frame.x, info.frame.y);
    let screen_clip = info.frame;

    let mut nodes: Vec<Node<Element>> = Vec::new();
    let mut window_close = None;
    // Depth-first, children pushed in reverse so nodes come out in pre-order.
    // `top`: every element between this one and the window has no frame, so
    // this one's frame is the first inside the window. `scrolling`: `clip`
    // is a scroll area's view.
    let mut stack: Vec<(Element, Option<usize>, Rect, bool, bool)> =
        vec![(window.clone(), None, screen_clip, false, false)];
    while let Some((element, parent, clip, top, scrolling)) = stack.pop() {
        let values = element.values(&attributes)?;
        let get = |a: A| values[a as usize].as_deref();

        let role_name = get(A::Role).and_then(cf::string).unwrap_or_default();
        let subrole = get(A::Subrole).and_then(cf::string);
        let role = match roles::map(&role_name, subrole.as_deref()) {
            Mapped::Role(role) => role,
            Mapped::Skip if parent.is_some() => continue,
            Mapped::Skip => Role::Window,
        };

        let screen = frame(get(A::Position), get(A::Size));
        // A frameless wrapper passes the question on: LibreOffice puts a
        // dialog's buttons in one, a thousand points above the window.
        if frames && top && screen.is_some_and(|f| !f.is_empty() && !f.intersects(&info.frame)) {
            return Ok(None);
        }
        let child_top = parent.is_none() || (top && screen.is_none_or(|f| f.is_empty()));
        let screen = if frames || parent.is_none() {
            screen
        } else {
            None
        };
        let mut clip = clip;
        if parent.is_none()
            && let Some(f) = screen
        {
            origin = (f.x, f.y);
            info.frame = f;
            clip = f;
        }
        let mut node = Node {
            handle: element.clone(),
            role,
            name: name(role, &get, subrole.as_deref()),
            value: value(role, &get),
            frame: screen.map(|f| Rect {
                x: f.x - origin.0,
                y: f.y - origin.1,
                ..f
            }),
            states: states(role, &get),
            actions: actions(role),
            parent,
            unread: 0,
        };
        if role.is_text_input() && node.name.is_empty() {
            node.name = label(&element);
        }

        let index = nodes.len();
        if subrole.as_deref() == Some("AXCloseButton") {
            window_close = Some(index);
        }
        let visible = screen.is_none_or(|f| f.is_empty() || f.intersects(&clip));
        // Chromium reports an element scrolled out of a page's view as a
        // flat box on the view's top or bottom edge. It still takes its
        // actions and value there, so it is read and listed: agents
        // otherwise scroll and read again for each field of a long form.
        let scrolled = scrolling && screen.is_some_and(|f| clamped(f, clip));
        // A window's title bar buttons hold only their glyphs, which AppKit
        // rebuilds without any notification whenever the window's key state
        // changes (Hush's synthetic focus does that on every step), so
        // reading them would report elements that come and go.
        let glyphs_only = matches!(
            subrole.as_deref(),
            Some("AXCloseButton" | "AXMinimizeButton" | "AXZoomButton" | "AXFullScreenButton")
        );
        let mut children = match get(A::Children) {
            Some(children) if visible && !glyphs_only => elements_of(children),
            _ => Vec::new(),
        };
        if scrolled {
            node.states.set(States::SCROLLED, true);
        }
        if !visible {
            node.states.set(States::OFFSCREEN, true);
        }
        if matches!(role, Role::Table | Role::Outline) && !children.is_empty() {
            let visible_rows = element.elements("AXVisibleRows");
            if !visible_rows.is_empty() {
                // Two round trips for the whole table, not one per row:
                // headers and other non-row children are what's left after
                // removing every row, compared locally.
                let rows: HashSet<Element> = element.elements("AXRows").into_iter().collect();
                node.unread = rows.len().saturating_sub(visible_rows.len());
                children.retain(|child| !rows.contains(child));
                children.extend(visible_rows);
            }
        }
        if nodes.len() + stack.len() + children.len() > BUDGET {
            node.unread += children.len();
            children.clear();
        }

        let (child_clip, child_scrolling) = match (role, screen) {
            // Attached panels have their own bounds. A native Open sheet
            // on a narrow document places its action buttons outside the
            // document rectangle, while keeping them in the sheet.
            (Role::Sheet, Some(f)) if !f.is_empty() => (f, false),
            // A web page scrolls itself, with no scroll area around it.
            (Role::ScrollArea | Role::WebArea, Some(f)) => (intersect(clip, f), true),
            _ => (clip, scrolling),
        };
        nodes.push(node);
        for child in children.into_iter().rev() {
            stack.push((child, Some(index), child_clip, child_top, child_scrolling));
        }
    }
    if let Some(index) = window_close {
        let buttons = nodes
            .iter()
            .enumerate()
            .filter(|(i, n)| {
                *i != index
                    && n.role == Role::Button
                    && !n.states.has(States::OFFSCREEN)
                    && (n.states.has(States::SCROLLED) || !n.frame.is_some_and(|f| f.is_empty()))
            })
            .map(|(_, n)| n.name.as_str());
        if let Some(label) = window_label(&nodes[index].name, buttons) {
            nodes[index].name = label;
        }
    }
    Ok(Some(Snapshot::new(app.clone(), info, nodes, menus)))
}

/// Titles of the app's menu bar menus, without the Apple menu.
pub(crate) fn menu_titles(app: &Element) -> Vec<String> {
    let Some(bar) = app.element("AXMenuBar") else {
        return Vec::new();
    };
    bar.elements("AXChildren")
        .iter()
        .skip(1)
        .filter_map(|item| item.string("AXTitle"))
        .filter(|title| !title.is_empty())
        .collect()
}

fn name<'a>(role: Role, get: &impl Fn(A) -> Option<&'a CFType>, subrole: Option<&str>) -> String {
    let text = |a: A| get(a).and_then(cf::string).filter(|s| !s.trim().is_empty());
    if role == Role::Text {
        return text(A::Value).unwrap_or_default();
    }
    text(A::Title)
        .or_else(|| text(A::Description))
        .or_else(|| role.is_text_input().then(|| text(A::Placeholder)).flatten())
        .or_else(|| subrole.and_then(roles::subrole_name).map(str::to_owned))
        .unwrap_or_default()
}

// Keep the normal spoken label unless it can also mean a button in the
// document. In that case make the window action explicit and speakable.
fn window_label<'a>(label: &str, mut others: impl Iterator<Item = &'a str>) -> Option<String> {
    let lower = label.to_lowercase();
    others
        .any(|other| {
            other
                .to_lowercase()
                .split(|c: char| !c.is_alphanumeric())
                .any(|w| w == lower)
        })
        .then(|| format!("{label} window"))
}

/// A text field's visible label, when it only exists as a separate element.
fn label(element: &Element) -> String {
    element
        .element("AXTitleUIElement")
        .and_then(|label| label.string("AXValue").or_else(|| label.string("AXTitle")))
        .unwrap_or_default()
}

fn value<'a>(role: Role, get: &impl Fn(A) -> Option<&'a CFType>) -> Option<String> {
    match role {
        Role::Text | Role::CheckBox | Role::Radio | Role::Switch => None,
        _ => get(A::Value).and_then(cf::string),
    }
}

fn states<'a>(role: Role, get: &impl Fn(A) -> Option<&'a CFType>) -> States {
    let flag = |a: A| get(a).and_then(cf::boolean).unwrap_or(false);
    let mut states = States::default();
    states.set(
        States::DISABLED,
        get(A::Enabled).and_then(cf::boolean) == Some(false),
    );
    states.set(States::FOCUSED, flag(A::Focused));
    states.set(States::SELECTED, flag(A::Selected));
    states.set(States::EXPANDED, flag(A::Expanded));
    if matches!(
        role,
        Role::CheckBox | Role::Radio | Role::Switch | Role::Tab
    ) {
        match get(A::Value).and_then(cf::number) {
            Some(n) if n >= 2.0 => states.set(States::MIXED, true),
            Some(n) if n >= 1.0 => states.set(States::CHECKED, true),
            _ => {}
        }
    }
    if role == Role::Tab && states.has(States::CHECKED) {
        states.set(States::SELECTED, true);
    }
    states
}

/// What the role normally supports. Hush tries the action and falls back
/// when an app says no, which is cheaper than asking every element first.
fn actions(role: Role) -> Actions {
    use Role::*;
    match role {
        Button | MenuButton | Disclosure | Link | CheckBox | Radio | Switch | Tab | MenuItem => {
            Actions::PRESS
        }
        PopUp | ComboBox => Actions::PRESS | Actions::SHOW_MENU,
        Slider | Stepper => Actions::INCREMENT | Actions::DECREMENT | Actions::SET_VALUE,
        TextField | TextArea | SearchField | SecureField => Actions::SET_VALUE | Actions::FOCUS,
        Row => Actions::SELECT,
        _ => Actions::default(),
    }
}

fn frame(position: Option<&CFType>, size: Option<&CFType>) -> Option<Rect> {
    let p = cf::point(position?)?;
    let s = cf::size(size?)?;
    Some(Rect {
        x: p.x,
        y: p.y,
        w: s.width,
        h: s.height,
    })
}

/// A flat box lying on the view's top or bottom edge: Chromium gives
/// what is above the view a height of 1, and what is below it 0.
fn clamped(f: Rect, view: Rect) -> bool {
    f.h <= 1.0 && f.w > 0.0 && (f.y == view.y || f.y == view.y + view.h)
}

fn intersect(a: Rect, b: Rect) -> Rect {
    let x = a.x.max(b.x);
    let y = a.y.max(b.y);
    let w = ((a.x + a.w).min(b.x + b.w) - x).max(0.0);
    let h = ((a.y + a.h).min(b.y + b.h) - y).max(0.0);
    Rect { x, y, w, h }
}

#[cfg(test)]
mod tests {
    use super::*;
    use hush_core::{Line, Locator, Miss, Ref};

    #[test]
    fn close_needs_a_choice_when_a_preview_and_the_window_can_both_close() {
        let title = name(Role::Button, &|_| None, Some("AXCloseButton"));
        assert_eq!(window_label(&title, ["Save", "Cancel"].into_iter()), None);
        assert!(window_label(&title, ["Close…"].into_iter()).is_some());
        let title = window_label(&title, ["Close preview"].into_iter()).unwrap();
        assert_eq!(title, "close window");
        let lines = ["Close preview", &title].map(|label| Line {
            r: Ref::parse(if label == title { "b2" } else { "b1" }).unwrap(),
            depth: 1,
            head: format!("button {label:?}"),
            tail: String::new(),
            position: None,
        });
        let find = |name: &str| {
            Locator {
                role: None,
                name: Some(name.to_owned()),
                nth: None,
            }
            .find(&lines)
        };
        assert!(matches!(find("Close"), Err(Miss::Many(_))));
        assert_eq!(find("Close preview"), Ok(lines[0].r));
        assert_eq!(find(&title), Ok(lines[1].r));
    }
}
