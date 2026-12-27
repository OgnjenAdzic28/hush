//! The engine against a scripted fake platform: a window whose contents
//! change when the engine acts on it, and which reports an event per change.

use std::cell::RefCell;
use std::time::Duration;
use std::time::Instant;

use hush_core::platform::{HoverDelivery, pointer_hover};
use hush_core::{
    Actions, Activity, AppInfo, Error, Image, Node, Op, Platform, Rect, Result, Role,
    ScriptLanguage, Snapshot, States, WindowInfo,
};

use crate::{Engine, ObserveOptions};

mod plans;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
enum H {
    Window,
    Save,
    Name,
    Sheet,
    Font,
    Menu,
    Helvetica,
    Courier,
    Stray,
    Message,
}

#[derive(Clone, Default)]
struct World {
    saved: bool,
    name: String,
    font: &'static str,
    menu_open: bool,
    press_unsupported: bool,
    /// A menu item with the same name in another menu of the window.
    stray_item: bool,
    /// Saving closes the window.
    closes_on_save: bool,
    /// Choosing an option leaves the popup's menu open until Escape.
    menu_sticks: bool,
    closed: bool,
    /// When Save closes the window, a new one with the same title opens.
    reopens: bool,
    /// The other window with the same title was open before this one.
    older: bool,
    /// The window that opens when Save closes this one has another title.
    renamed: bool,
    /// The app has no windows until File > New opens one.
    windowless: bool,
    /// The window is minimized until the platform shows it out of sight.
    minimized: bool,
    /// The platform can't show a minimized window out of sight.
    stays_minimized: bool,
    /// The app is installed but not running until it is launched.
    stopped: bool,
    /// Successive window lists during an app launch.
    launch_windows: std::collections::VecDeque<Vec<WindowInfo>>,
    /// cmd+n opens a second window, which becomes the main one.
    opens_on_cmd_n: bool,
    /// The second window is open; its Name field holds this text.
    second: Option<String>,
    /// An untitled dialog is open that the app doesn't make its main window.
    dialog: bool,
    dialog_after: usize,
    received: Vec<u64>,
    /// The document saves by itself (an autosave, another person's edit)
    /// after this many event count checks, and reports an event.
    saves_after_polls: u32,
    /// That save reports no event, as some apps' changes don't.
    saves_silently: bool,
    ignores_pointer: bool,
    ignores_set: bool,
    retitles_on_save: bool,
    busy_titles_after_edit: usize,
    view_selector: Option<Role>,
    replace_selector: bool,
    label_in_cell: bool,
    reset_on_save: bool,
    save_hover: Option<HoverDelivery>,
    drawn: bool,
    menu_reads: usize,
    /// The Name field is a password field.
    secret_name: bool,
    /// Place the unnamed input on the same row as the Save button.
    unnamed_field: bool,
    /// A message shown in the window, as static text.
    message: Option<String>,
    /// The captions the last recording stopped with.
    captions: Vec<String>,
    /// The user is in the app from this `apps` call to that one.
    visit: Option<(u32, u32)>,
    apps_calls: u32,
    ops: Vec<String>,
    activity: Activity,
    /// Whole-window reads so far, and how many had happened when the
    /// first op ran.
    reads: u32,
    native_reads: u32,
    reads_at_first_op: Option<u32>,
    /// The popup's menu shows its items only after this many more reads, as
    /// a real menu comes up a moment after the press.
    menu_late: u32,
}

#[derive(Clone)]
struct Fake {
    world: RefCell<World>,
}

fn app() -> AppInfo {
    AppInfo {
        name: "Editor".into(),
        pid: Some(42),
        id: Some("com.example.editor".into()),
        path: None,
        frontmost: false,
    }
}

fn window() -> WindowInfo {
    WindowInfo {
        id: 7,
        title: "Doc".into(),
        frame: Rect {
            x: 0.0,
            y: 0.0,
            w: 800.0,
            h: 600.0,
        },
        main: true,
        minimized: false,
    }
}

fn element(handle: H, role: Role, name: &str, parent: Option<usize>) -> Node<H> {
    Node {
        handle,
        role,
        name: name.into(),
        value: None,
        frame: Some(Rect {
            x: 10.0,
            y: 10.0,
            w: 100.0,
            h: 20.0,
        }),
        states: States::default(),
        actions: match role {
            Role::Button | Role::PopUp | Role::MenuItem => Actions::PRESS,
            _ => Actions::default(),
        },
        parent,
        unread: 0,
    }
}

impl Fake {
    fn new() -> Fake {
        Fake {
            world: RefCell::new(World {
                font: "Courier",
                ..World::default()
            }),
        }
    }

    fn changed(&self, op: String) {
        let mut world = self.world.borrow_mut();
        world.ops.push(op);
        world.activity.events += 1;
        world.activity.last = Some(Instant::now());
    }

    fn ops(&self) -> Vec<String> {
        self.world.borrow().ops.clone()
    }
}

impl Platform for Fake {
    type Handle = H;

    fn apps(&self, _query: Option<&str>) -> Result<Vec<AppInfo>> {
        let mut app = app();
        let mut world = self.world.borrow_mut();
        if world.stopped {
            app.pid = None;
        }
        world.apps_calls += 1;
        app.frontmost = world
            .visit
            .is_some_and(|(from, to)| (from..to).contains(&world.apps_calls));
        Ok(vec![app])
    }

    fn launch(&self, _app: &AppInfo) -> Result<()> {
        self.world.borrow_mut().stopped = false;
        self.changed("Launch".into());
        Ok(())
    }

    fn show_out_of_sight(&self, _app: &AppInfo, _window: &WindowInfo) -> Result<()> {
        let mut world = self.world.borrow_mut();
        if world.stays_minimized {
            return Err(Error::Unsupported("can't show it".into()));
        }
        world.minimized = false;
        world.ops.push("show out of sight".into());
        Ok(())
    }

    fn windows(&self, _app: &AppInfo) -> Result<Vec<WindowInfo>> {
        if let Some(windows) = self.world.borrow_mut().launch_windows.pop_front() {
            return Ok(windows);
        }
        if self.world.borrow().windowless {
            return Ok(Vec::new());
        }
        let mut windows = vec![window()];
        windows[0].minimized = self.world.borrow().minimized;
        if !self.world.borrow().name.is_empty() && self.world.borrow().busy_titles_after_edit > 0 {
            self.world.borrow_mut().busy_titles_after_edit -= 1;
            windows[0].title = "Working…".into();
        }
        if self.world.borrow().view_selector.is_some() && self.world.borrow().saved {
            windows[0].title = "Summary".into();
        }
        if self.world.borrow().retitles_on_save && self.world.borrow().saved {
            windows[0].title = "Saved".into();
        }
        if self.world.borrow().closed && self.world.borrow().reopens {
            windows[0].id = if self.world.borrow().older { 3 } else { 9 };
            if self.world.borrow().renamed {
                windows[0].title = "Next".into();
            }
        }
        if self.world.borrow().second.is_some() {
            windows[0].main = false;
            windows.push(WindowInfo {
                id: 8,
                title: "Doc 2".into(),
                main: true,
                ..window()
            });
        }
        {
            let mut world = self.world.borrow_mut();
            if world.dialog_after > 0 {
                world.dialog_after -= 1;
                world.dialog = world.dialog_after == 0;
            }
        }
        if self.world.borrow().dialog {
            windows.push(WindowInfo {
                id: 12,
                title: String::new(),
                frame: Rect {
                    x: 100.0,
                    y: 100.0,
                    w: 400.0,
                    h: 200.0,
                },
                main: false,
                minimized: false,
            });
        }
        Ok(windows)
    }

    fn file_panel(
        &self,
        _app: &AppInfo,
        _window: &WindowInfo,
        path: &str,
        save: bool,
        check: &dyn Fn(&str) -> Result<()>,
    ) -> Result<()> {
        check(if save { "Export" } else { "Attach" })?;
        self.changed(format!("file {path}"));
        Ok(())
    }

    fn menus(&self, _app: &AppInfo) -> Result<Vec<hush_core::MenuEntry>> {
        self.world.borrow_mut().menu_reads += 1;
        let entry = |path: &[&str], enabled| hush_core::MenuEntry {
            path: path.iter().map(|s| s.to_string()).collect(),
            shortcut: None,
            enabled,
        };
        Ok(vec![
            entry(&["Editor", "About Editor"], true),
            entry(&["File", "New"], true),
            entry(&["File", "Revert"], false),
            entry(&["Tools", "Word Count…"], true),
        ])
    }

    fn press_menu(&self, _app: &AppInfo, path: &[String]) -> Result<()> {
        if path != ["File", "New"] {
            return Err(Error::NotFound(format!(
                "no menu item {}",
                path.join(" > ")
            )));
        }
        self.world.borrow_mut().windowless = false;
        self.changed(format!("PressMenu({})", path.join(" > ")));
        Ok(())
    }

    fn read(&self, app: &AppInfo, window: &WindowInfo) -> Result<Snapshot<H>> {
        self.world.borrow_mut().reads += 1;
        let world = self.world.borrow();
        if world.closed && !(world.reopens && matches!(window.id, 3 | 9)) {
            return Err(Error::Stale("window \"Doc\" is gone".into()));
        }
        let mut nodes = vec![element(H::Window, Role::Window, "Doc", None)];
        if window.id == 12 {
            nodes[0].role = Role::Dialog;
        }
        if world.stray_item {
            nodes.push(element(H::Stray, Role::MenuItem, "Helvetica", Some(0)));
        }
        let role = if world.secret_name {
            Role::SecureField
        } else {
            Role::TextField
        };
        let mut name = element(H::Name, role, "Name", Some(0));
        name.value = Some(match (window.id, &world.second) {
            (8, Some(second)) => second.clone(),
            _ => world.name.clone(),
        });
        if world.unnamed_field {
            name.name.clear();
            name.actions = Actions::SET_VALUE;
            name.frame.as_mut().unwrap().x = 118.0;
        }
        nodes.push(name);
        let mut font = element(H::Font, Role::PopUp, "Font", Some(0));
        if world.unnamed_field {
            font.frame.as_mut().unwrap().y = 50.0;
        }
        font.value = Some(world.font.into());
        let font_index = nodes.len();
        nodes.push(font);
        let late = world.menu_late > 0;
        drop(world);
        if late {
            self.world.borrow_mut().menu_late -= 1;
        }
        let world = self.world.borrow();
        if world.menu_open && !late {
            nodes.push(element(H::Menu, Role::Menu, "", Some(font_index)));
            nodes.push(element(
                H::Helvetica,
                Role::MenuItem,
                "Helvetica",
                Some(font_index + 1),
            ));
            nodes.push(element(
                H::Courier,
                Role::MenuItem,
                "Courier",
                Some(font_index + 1),
            ));
        }
        if let Some(message) = &world.message {
            let role = if world.drawn { Role::Seen } else { Role::Text };
            nodes.push(element(H::Message, role, message, Some(0)));
        }
        if let Some(role) = world.view_selector {
            let handle = if world.saved && world.replace_selector {
                H::Sheet
            } else {
                H::Save
            };
            let mut view = element(handle, role, "Overview", Some(0));
            view.actions = Actions::PRESS;
            view.states.set(States::SELECTED, world.saved);
            // A checked row can still be unselected.
            view.states.set(States::CHECKED, role == Role::Row);
            if world.label_in_cell {
                view.name.clear();
                let index = nodes.len();
                nodes.push(view);
                nodes.push(element(H::Stray, Role::Cell, "", Some(index)));
                nodes.push(element(H::Message, Role::Text, "Overview", Some(index + 1)));
            } else {
                nodes.push(view);
            }
        } else if world.saved {
            nodes.push(element(H::Sheet, Role::Sheet, "Saved", Some(0)));
        } else {
            nodes.push(element(H::Save, Role::Button, "Save", Some(0)));
        }
        Ok(Snapshot::new(
            app.clone(),
            window.clone(),
            nodes,
            if world.drawn && !world.name.is_empty() {
                vec!["File".into(), "Tools".into()]
            } else {
                vec!["File".into()]
            },
        ))
    }

    fn hover(
        &self,
        app: &AppInfo,
        window: &WindowInfo,
        handle: Option<&H>,
        at: Option<(f64, f64)>,
    ) -> Result<HoverDelivery> {
        if handle == Some(&H::Save)
            && let Some(result) = self.world.borrow().save_hover.clone()
        {
            return Ok(result);
        }
        pointer_hover(self, app, window, at)
    }

    fn help(&self, handle: &H) -> Option<String> {
        (*handle == H::Save).then(|| format!("Save a copy\n# tip {}", "文".repeat(300)))
    }

    fn play(
        &self,
        _app: &AppInfo,
        _window: &WindowInfo,
        events: &[hush_core::Timed],
    ) -> Result<hush_core::Played> {
        let first = events.first().map(|e| e.input);
        let last = events.last().map(|e| e.input);
        if self.world.borrow().ignores_pointer {
            return Ok(hush_core::Played::default());
        }
        self.changed(format!(
            "Play {} events {first:?} .. {last:?}",
            events.len()
        ));
        Ok(hush_core::Played::default())
    }

    fn read_native(&self, app: &AppInfo, window: &WindowInfo) -> Result<Snapshot<H>> {
        self.world.borrow_mut().native_reads += 1;
        self.read(app, window)
    }

    fn activity(&self, _app: &AppInfo) -> Activity {
        let mut world = self.world.borrow_mut();
        if world.saves_after_polls > 0 {
            world.saves_after_polls -= 1;
            if world.saves_after_polls == 0 {
                world.saved = true;
                if !world.saves_silently {
                    world.activity.events += 1;
                }
            }
        }
        world.activity
    }

    fn perform(&self, _app: &AppInfo, window: &WindowInfo, op: Op<'_, H>) -> Result<()> {
        let text = format!("{op:?}");
        {
            let mut world = self.world.borrow_mut();
            world.received.push(window.id);
            if world.reads_at_first_op.is_none() {
                world.reads_at_first_op = Some(world.reads);
            }
        }
        match op {
            Op::Press(_) if self.world.borrow().press_unsupported => {
                return Err(Error::Unsupported("no press here".into()));
            }
            Op::Select(H::Save) if !self.world.borrow().ignores_set => {
                self.world.borrow_mut().saved = true;
            }
            Op::Press(H::Save) | Op::Click { .. } => {
                let mut world = self.world.borrow_mut();
                world.saved = true;
                if world.reset_on_save {
                    world.name.clear();
                }
                world.closed = world.closes_on_save;
            }
            Op::Press(H::Font) => self.world.borrow_mut().menu_open = true,
            Op::Press(H::Courier) => {
                let mut world = self.world.borrow_mut();
                world.font = "Courier";
                world.menu_open = world.menu_sticks;
            }
            Op::Press(H::Helvetica) => {
                let mut world = self.world.borrow_mut();
                world.font = "Helvetica";
                world.menu_open = world.menu_sticks;
            }
            Op::Key { combo, .. } => {
                let mut world = self.world.borrow_mut();
                world.menu_open = false;
                if combo.to_string() == "cmd+o" {
                    world.dialog_after = 2;
                }
                if combo.to_string() == "enter" && window.id == 12 {
                    world.dialog = false;
                }
                if combo.to_string() == "down" && world.message.is_some() {
                    world.message = Some(format!(
                        "{}{}",
                        "A long document ".repeat(10),
                        "read to the end"
                    ));
                }
                if combo.to_string() == "up" {
                    world.message = None;
                }
                if world.opens_on_cmd_n && combo.to_string() == "cmd+n" {
                    world.second = Some(String::new());
                }
            }
            Op::Lane if self.world.borrow().opens_on_cmd_n => {
                self.world.borrow_mut().second = Some(String::new());
            }
            Op::SetValue(H::Name, text) if !self.world.borrow().ignores_set => {
                self.world.borrow_mut().name = text.to_owned();
            }
            Op::Type { text, .. } => {
                let mut world = self.world.borrow_mut();
                match (window.id, &mut world.second) {
                    (8, Some(second)) => second.push_str(text),
                    _ => world.name.push_str(text),
                }
            }
            _ => {}
        }
        self.changed(text);
        Ok(())
    }

    fn capture(
        &self,
        _window: &WindowInfo,
        _region: Option<Rect>,
        _max_width: u32,
    ) -> Result<Image> {
        Err(Error::Unsupported("no screen".into()))
    }

    fn record_start(&self, window: &WindowInfo) -> Result<u64> {
        self.changed(format!("RecordStart({})", window.id));
        Ok(window.id)
    }

    fn record_cancel(&self, id: u64) {
        self.changed(format!("RecordCancel({id})"));
    }

    fn record_stop(
        &self,
        id: u64,
        _marks: &[hush_core::cursor::Mark],
        captions: &[hush_core::caption::Caption],
        _label: &str,
        _out: &std::path::Path,
    ) -> Result<String> {
        self.world.borrow_mut().captions = captions.iter().map(|c| c.text.clone()).collect();
        self.changed(format!("RecordStop({id})"));
        Ok("wrote the movie".into())
    }

    fn script(&self, _app: &AppInfo, _source: &str, _language: ScriptLanguage) -> Result<String> {
        Ok("done".into())
    }
}

fn steps(lines: &[&str]) -> Vec<String> {
    lines.iter().map(|s| s.to_string()).collect()
}

#[test]
fn controls_reads_once_without_pixels_and_keeps_the_outline_refs() {
    let mut engine = Engine::new(Fake::new());
    // The fake has no screen and rejects every capture.
    let view = engine.controls("Editor", Some("Doc")).unwrap();
    assert_eq!(view.title, "Doc");
    assert!(
        view.marks
            .iter()
            .any(|mark| mark.line == "b1 button \"Save\"")
    );
    assert_eq!(engine.platform().world.borrow().reads, 1);
    assert_eq!(engine.platform().world.borrow().native_reads, 1);
    // A private file must not consume the next textual update.
    let first = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert!(first.contains("b1 button \"Save\""), "{first}");
    engine.platform().world.borrow_mut().saved = true;
    let changed = engine.controls("Editor", None).unwrap();
    assert!(changed.marks.iter().any(|m| m.line == "e2 sheet \"Saved\""));
    let diff = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert_eq!(diff, "- b1 button \"Save\"\n+ e2 sheet \"Saved\"\n");
}

#[test]
fn observe_shows_the_outline_once_then_only_changes() {
    let mut engine = Engine::new(Fake::new());
    let first = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert!(first.starts_with("# Editor · window \"Doc\""), "{first}");
    assert!(first.contains("b1 button \"Save\""), "{first}");

    let again = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert_eq!(again, "# Editor · no change since the last look\n");

    engine.platform().world.borrow_mut().saved = true;
    let changed = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert_eq!(changed, "- b1 button \"Save\"\n+ e2 sheet \"Saved\"\n");
}

#[test]
fn a_minimized_window_is_shown_out_of_sight_and_read() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().minimized = true;
    let first = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert!(first.contains("b1 button \"Save\""), "{first}");
    assert_eq!(
        engine.platform().world.borrow().ops,
        ["show out of sight"],
        "shown once, before the read"
    );
    // By name too.
    engine.platform().world.borrow_mut().minimized = true;
    let report = engine
        .act("Editor", Some("Doc"), &steps(&["click b1"]))
        .unwrap();
    assert!(report.contains("sheet \"Saved\""), "{report}");
}

#[test]
fn a_minimized_window_the_platform_cannot_show_is_refused_as_before() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().minimized = true;
    engine.platform().world.borrow_mut().stays_minimized = true;
    let refused = engine
        .observe("Editor", ObserveOptions::default())
        .unwrap_err();
    assert!(
        refused.to_string().contains("windows are minimized"),
        "{refused}"
    );
}

#[test]
fn an_act_starts_from_the_last_read_when_the_app_reported_nothing_since() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().activity.events = 1;
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let after_observe = engine.platform().world.borrow().reads;
    engine.act("Editor", None, &steps(&["click b1"])).unwrap();
    assert_eq!(
        engine.platform().world.borrow().reads_at_first_op,
        Some(after_observe),
        "no read between the observe and the click"
    );
}

#[test]
fn an_act_refreshes_a_native_only_controls_read_even_without_events() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().activity.events = 1;
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.controls("Editor", None).unwrap();
    let reads = engine.platform().world.borrow().reads;
    engine.act("Editor", None, &steps(&["click b1"])).unwrap();
    assert_eq!(
        engine.platform().world.borrow().reads_at_first_op,
        Some(reads + 1),
        "native controls cannot stand in for the whole window"
    );
}

#[test]
fn an_act_reads_again_after_the_app_reported_a_change() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().activity.events = 1;
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let after_observe = engine.platform().world.borrow().reads;
    engine.platform().world.borrow_mut().activity.events += 1;
    engine.act("Editor", None, &steps(&["click b1"])).unwrap();
    assert_eq!(
        engine.platform().world.borrow().reads_at_first_op,
        Some(after_observe + 1)
    );
}

#[test]
fn a_step_behind_a_dialog_the_batch_opened_is_refused() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    // Save opens a sheet; the field is behind it.
    let report = engine
        .act("Editor", None, &steps(&["click b1", "set t1 \"after\""]))
        .unwrap();
    assert!(report.contains("stopped at step 2"), "{report}");
    assert!(report.contains("behind a dialog"), "{report}");
    assert!(
        !engine
            .platform()
            .ops()
            .iter()
            .any(|op| op.starts_with("SetValue")),
        "{:?}",
        engine.platform().ops()
    );
}

#[test]
fn pick_waits_for_a_menu_that_comes_up_late() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().menu_late = 3;
    let report = engine
        .act("Editor", None, &steps(&["pick p1 Courier"]))
        .unwrap();
    assert!(report.starts_with("# 1/1 steps"), "{report}");
    assert_eq!(engine.platform().world.borrow().font, "Courier");
}

#[test]
fn act_runs_the_batch_and_answers_with_the_change() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act("Editor", None, &steps(&["type t1 \"Q4\"", "click b1"]))
        .unwrap();
    assert!(report.starts_with("# 2/2 steps · "), "{report}");
    assert!(
        report.contains("~ t1 field \"Name\": = \"\" → = \"Q4\""),
        "{report}"
    );
    assert!(report.contains("- b1 button \"Save\""), "{report}");
    assert_eq!(
        engine.platform().ops(),
        ["Type { text: \"Q4\", into: Some(Name) }", "Press(Save)"]
    );
}

#[test]
fn new_text_the_outline_cut_short_is_shown_once_in_full() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let long = "Invoice NAR-773 covers the amplifier repair. ".repeat(4);
    engine.platform().world.borrow_mut().message = Some(long.clone());
    // A message appears, longer than the outline shows: new, so in full.
    let first = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert!(first.contains("# in full:\n"), "{first}");
    assert!(first.contains(long.trim()), "{first}");

    // Already read in full: a later look doesn't repeat it.
    engine.platform().world.borrow_mut().saved = true;
    let again = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert!(!again.contains("in full"), "{again}");
}

#[test]
fn text_the_agent_typed_is_not_echoed_in_full() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let long = "x".repeat(200);
    let report = engine
        .act("Editor", None, &steps(&[&format!("type t1 \"{long}\"")]))
        .unwrap();
    assert!(report.contains("(200 chars)"), "{report}");
    assert!(!report.contains("in full"), "{report}");
}

#[test]
fn a_window_that_becomes_main_later_doesnt_take_the_agents_refs() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    // A dialog or second window becomes the app's main window on its own.
    engine.platform().world.borrow_mut().second = Some(String::new());
    let report = engine.act("Editor", None, &steps(&["click b1"])).unwrap();
    assert!(
        report.contains("# staying in window \"Doc\"; Editor's front window is now \"Doc 2\""),
        "{report}"
    );
    assert_eq!(engine.platform().ops(), ["Press(Save)"]);
    // Named, the new window is used, and from then on it is the one.
    engine
        .observe(
            "Editor",
            ObserveOptions {
                window: Some("Doc 2"),
                ..ObserveOptions::default()
            },
        )
        .unwrap();
    let again = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert!(!again.contains("staying in"), "{again}");
}

#[test]
fn a_refused_press_falls_back_to_a_pointer_click_on_the_element() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().press_unsupported = true;
    let report = engine.act("Editor", None, &steps(&["click b1"])).unwrap();
    assert!(report.contains("+ e2 sheet \"Saved\""), "{report}");
    assert_eq!(
        engine.platform().ops(),
        ["Click { x: 60.0, y: 20.0, button: Left, count: 1 }"]
    );
}

#[test]
fn the_batch_stops_at_the_first_failure_and_still_reports_the_change() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act(
            "Editor",
            None,
            &steps(&["click b1", "click b1", "type t1 \"never\""]),
        )
        .unwrap();
    assert!(report.starts_with("# 1/3 steps"), "{report}");
    assert!(
        report.contains("stopped at step 2 (`click b1`): stale: b1 isn't in the window"),
        "{report}"
    );
    assert!(report.contains("+ e2 sheet \"Saved\""), "{report}");
    assert!(
        !engine
            .platform()
            .ops()
            .iter()
            .any(|op| op.contains("never"))
    );
}

#[test]
fn a_batch_reads_the_end_of_a_document_before_navigating_away() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().message = Some("Welcome".into());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act("Editor", None, &steps(&["key down", "key up"]))
        .unwrap();
    assert_eq!(report.matches("read to the end").count(), 1, "{report}");
    let past = report.split_once("# at the end:").unwrap().0;
    assert!(
        past.lines()
            .any(|l| l.starts_with("text \"A long document")),
        "{past}"
    );
}

#[test]
fn a_value_a_later_step_replaces_is_still_reported() {
    // Opening one message after another in one call reads them all.
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act("Editor", None, &steps(&["type t1 ab", "type t1 cd"]))
        .unwrap();
    let step_one = report
        .find("# after step 1 (`type t1 ab`):")
        .expect(&report);
    let end = report.find("# at the end:").expect(&report);
    assert!(step_one < end, "{report}");
    assert!(!report[..end].contains("t1 field"), "{report}");
    assert!(report[end..].contains("t1 field"), "{report}");
    assert!(report[step_one..end].contains("\"ab\""), "{report}");
    assert!(report[end..].contains("\"abcd\""), "{report}");
}

#[test]
fn a_step_named_by_its_label_still_reports_what_it_replaced() {
    // A locator reads the window again before its step: the step before
    // must be recorded first.
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act(
            "Editor",
            None,
            &steps(&["type t1 ab", "type field \"Name\" cd"]),
        )
        .unwrap();
    assert!(
        report.contains("# after step 1 (`type t1 ab`):"),
        "{report}"
    );
    assert!(report.contains("\"ab\""), "{report}");
}

#[test]
fn a_batch_that_replaces_nothing_reports_as_before() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act("Editor", None, &steps(&["type t1 only"]))
        .unwrap();
    assert!(!report.contains("# after step"), "{report}");
    assert!(!report.contains("# at the end"), "{report}");
}

#[test]
fn a_value_that_only_goes_back_and_forth_is_named() {
    // GnuCash's R cell went n, c, n, c under a dozen clicks and keys.
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let mut reports = Vec::new();
    for option in ["helvetica", "courier", "helvetica"] {
        let step = format!("pick p1 {option}");
        reports.push(
            engine
                .act("Editor", None, &steps(&[step.as_str()]))
                .unwrap(),
        );
    }
    assert!(
        !reports[1].contains("only goes back and forth"),
        "{}",
        reports[1]
    );
    assert!(
        reports[2].contains("# p1 only goes back and forth between \"Courier\", \"Helvetica\""),
        "{}",
        reports[2]
    );
}

#[test]
fn the_value_of_a_line_leaves_out_its_state_words() {
    assert_eq!(crate::act::value_of(r#" = "c" [selected]"#), Some(r#""c""#));
    assert_eq!(crate::act::value_of(" = on"), Some("on"));
    assert_eq!(crate::act::value_of(" [selected]"), None);
}

#[test]
fn pick_opens_a_popup_and_chooses_the_option_by_name() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act("Editor", None, &steps(&["pick p1 helvetica"]))
        .unwrap();
    assert!(
        report.contains("~ p1 popup \"Font\": = \"Courier\" → = \"Helvetica\""),
        "{report}"
    );
    assert_eq!(engine.platform().ops(), ["Press(Font)", "Press(Helvetica)"]);
}

#[test]
fn bad_steps_are_rejected_before_anything_runs() {
    let mut engine = Engine::new(Fake::new());
    let error = engine
        .act("Editor", None, &steps(&["click b1", "fly away"]))
        .unwrap_err();
    assert!(error.to_string().contains("step 2 (`fly away`)"), "{error}");
    assert!(engine.platform().ops().is_empty());
}

#[test]
fn wait_for_text_returns_once_it_appears() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().saved = true;
    let report = engine
        .act("Editor", None, &steps(&["wait text \"saved\" within 1s"]))
        .unwrap();
    assert!(report.starts_with("# 1/1 steps"), "{report}");
    let timeout = engine
        .act("Editor", None, &steps(&["wait text \"nope\" within 0.1s"]))
        .unwrap();
    assert!(timeout.contains("stopped at step 1"), "{timeout}");
}

#[test]
fn wait_change_returns_with_what_changed_once_the_app_changes() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().saves_after_polls = 20;
    let started = std::time::Instant::now();
    let report = engine
        .act("Editor", None, &steps(&["wait change within 10s"]))
        .unwrap();
    assert!(report.starts_with("# 1/1 steps"), "{report}");
    assert!(report.contains("- b1 button \"Save\""), "{report}");
    assert!(
        started.elapsed() < Duration::from_secs(2),
        "it answered on the event, not the deadline"
    );
}

#[test]
fn wait_change_still_sees_a_change_that_reports_no_event() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    {
        let mut world = engine.platform().world.borrow_mut();
        world.saves_after_polls = 20;
        world.saves_silently = true;
    }
    let started = std::time::Instant::now();
    let report = engine
        .act("Editor", None, &steps(&["wait change within 10s"]))
        .unwrap();
    assert!(report.contains("- b1 button \"Save\""), "{report}");
    assert!(started.elapsed() < Duration::from_secs(2), "{report}");
}

#[test]
fn wait_change_on_an_element_ignores_the_rest_of_the_window() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().saves_after_polls = 5;
    let report = engine
        .act("Editor", None, &steps(&["wait change t1 within 0.3s"]))
        .unwrap();
    assert!(report.contains("nothing changed in 0.3 s"), "{report}");
    let missing = engine
        .act("Editor", None, &steps(&["wait change field \"Nope\""]))
        .unwrap();
    assert!(missing.contains("can't change"), "{missing}");
}

#[test]
fn a_kept_value_goes_into_later_steps_without_being_echoed() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().name = "Invoice 2026-118".into();
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act("Editor", None, &steps(&["keep invoice t1"]))
        .unwrap();
    assert!(report.contains("# kept invoice (16 chars)"), "{report}");
    assert!(
        !report.contains("2026-118"),
        "the value isn't echoed: {report}"
    );
    // A later call, as another app's act would be, uses it.
    let report = engine
        .act("Editor", None, &steps(&["type t1 \"Re: {invoice} {x}\""]))
        .unwrap();
    assert!(!report.contains("stopped"), "{report}");
    assert_eq!(
        engine.platform().ops().last().unwrap(),
        "Type { text: \"Re: Invoice 2026-118 {x}\", into: Some(Name) }"
    );
    engine.forget();
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine
        .act("Editor", None, &steps(&["type t1 \"{invoice}\""]))
        .unwrap();
    assert_eq!(
        engine.platform().ops().last().unwrap(),
        "Type { text: \"{invoice}\", into: Some(Name) }",
        "a new session keeps nothing"
    );
}

#[test]
fn save_keeps_a_name_where_only_a_filled_value_parses() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().name = "3".into();
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act("Editor", None, &steps(&["keep n t1", "key tab x{n}"]))
        .unwrap();
    assert!(!report.contains("stopped"), "{report}");
    let saved = engine.save().unwrap();
    assert!(saved.contains("key tab x{n}"), "{saved}");
    assert!(!saved.contains("x3"), "{saved}");
}

#[test]
fn save_writes_a_kept_value_as_its_name() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().name = "secret-118".into();
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine
        .act(
            "Editor",
            None,
            &steps(&[
                "keep code t1",
                "type t1 \"{code}\"",
                "click button \"{code}\"",
            ]),
        )
        .unwrap();
    let saved = engine.save().unwrap();
    assert!(!saved.contains("secret-118"), "{saved}");
    assert!(saved.contains("keep code field \"Name\""), "{saved}");
    assert!(saved.contains("type field \"Name\" \"{code}\""), "{saved}");

    // A locator that names its element by a kept value stays a locator.
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().name = "Save".into();
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act(
            "Editor",
            None,
            &steps(&["keep label t1", "click button \"{label}\""]),
        )
        .unwrap();
    assert!(!report.contains("stopped"), "{report}");
    let saved = engine.save().unwrap();
    assert!(saved.contains("click button \"{label}\""), "{saved}");
}

#[test]
fn a_confirm_word_stops_the_press_until_the_step_is_marked_agreed() {
    let mut engine = Engine::new(Fake::new());
    engine.set_limits(hush_core::Limits::parse("confirm Editor: save").unwrap());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    for step in ["click b1", "click button \"Save\""] {
        let report = engine.act("Editor", None, &steps(&[step])).unwrap();
        assert!(
            report.contains("asked before an agent presses \"Save\""),
            "{report}"
        );
        assert!(report.contains(&format!("`confirm {step}`")), "{report}");
    }
    assert!(engine.platform().ops().is_empty(), "nothing was pressed");
    let report = engine
        .act("Editor", None, &steps(&["confirm click b1"]))
        .unwrap();
    assert!(!report.contains("stopped"), "{report}");
    assert_eq!(engine.platform().ops(), ["Press(Save)"]);
}

#[test]
fn a_confirm_word_is_checked_on_the_option_pick_really_chooses() {
    let mut engine = Engine::new(Fake::new());
    engine.set_limits(hush_core::Limits::parse("confirm Helvetica").unwrap());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act("Editor", None, &steps(&["pick p1 helv"]))
        .unwrap();
    assert!(report.contains("presses \"Helvetica\""), "{report}");
    let ops = engine.platform().ops();
    assert!(!ops.iter().any(|op| op.contains("Helvetica")), "{ops:?}");
    assert!(
        ops.last().unwrap().contains("Escape"),
        "the menu is closed: {ops:?}"
    );
}

#[test]
fn ask_gives_a_laned_window_back_and_waits_for_the_user_to_come_and_go() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.act("Editor", None, &steps(&["lane"])).unwrap();
    let calls = engine.platform().world.borrow().apps_calls;
    engine.platform().world.borrow_mut().visit = Some((calls + 3, calls + 6));
    let report = engine.act("Editor", None, &steps(&["ask"])).unwrap();
    assert!(report.contains("the user was done after"), "{report}");
    assert!(
        engine.platform().ops().contains(&"HandOver".to_owned()),
        "given back"
    );
    // In front when it starts, then left for the chat: not done yet.
    let calls = engine.platform().world.borrow().apps_calls;
    engine.platform().world.borrow_mut().visit = Some((calls, calls + 3));
    let report = engine
        .act("Editor", None, &steps(&["ask within 1s"]))
        .unwrap();
    assert!(report.contains("hadn't finished"), "{report}");
}

#[test]
fn ask_until_a_condition_and_tells_when_the_user_never_came() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    // The user already finished (the sheet says so) by the first look.
    engine.platform().world.borrow_mut().saved = true;
    let report = engine
        .act(
            "Editor",
            None,
            &steps(&["ask until text \"saved\" within 5s"]),
        )
        .unwrap();
    assert!(report.contains("the user was done"), "{report}");
    assert!(
        !engine.platform().ops().contains(&"Unlane".to_owned()),
        "never laned"
    );
    let report = engine
        .act("Editor", None, &steps(&["ask within 0.3s"]))
        .unwrap();
    assert!(
        report.contains("they never switched to the app"),
        "{report}"
    );
}

#[test]
fn looking_at_one_part_does_not_hide_changes_elsewhere() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().saved = true;
    let part = ObserveOptions {
        focus: Some(hush_core::Ref::parse("t1").unwrap()),
        ..ObserveOptions::default()
    };
    engine.observe("Editor", part).unwrap();
    let next = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert!(next.contains("- b1 button \"Save\""), "{next}");
}

#[test]
fn a_step_that_closes_the_window_still_gets_its_report() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().closes_on_save = true;
    let report = engine.act("Editor", None, &steps(&["click b1"])).unwrap();
    assert!(report.starts_with("# 1/1 steps"), "{report}");
    assert!(report.contains("window \"Doc\" is gone"), "{report}");
}

#[test]
fn a_closed_window_names_the_windows_the_app_still_has() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().second = Some(String::new());
    engine.platform().world.borrow_mut().closes_on_save = true;
    let report = engine.act("Editor", None, &steps(&["click b1"])).unwrap();
    assert!(
        report.contains("window \"Doc\" is gone")
            && report.contains("Editor still has window \"Doc 2\"; observe it"),
        "{report}"
    );
}

#[test]
fn a_window_replaced_by_one_with_the_same_title_is_shown_whole() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().closes_on_save = true;
    engine.platform().world.borrow_mut().reopens = true;
    let report = engine
        .act("Editor", Some("Doc"), &steps(&["click b1"]))
        .unwrap();
    assert!(
        report.contains("a new one with the same title opened")
            && report.contains("t1 field \"Name\"")
            && !report.contains("is gone"),
        "{report}"
    );
    // The new window is the one this session now works in, already seen.
    let again = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert!(again.contains("no change since the last look"), "{again}");
}

#[test]
fn a_window_that_opens_during_an_act_on_a_named_window_is_reported() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().opens_on_cmd_n = true;
    let report = engine
        .act("Editor", Some("Doc"), &steps(&["key cmd+n"]))
        .unwrap();
    assert!(
        report.contains(
            "# Editor opened window \"Doc 2\" during this; this is it (to work there, name it with window)"
        ) && report.contains("field \"Name\""),
        "{report}"
    );
    // The window was there before the next act began: not reported again.
    let again = engine
        .act("Editor", Some("Doc"), &steps(&["focus t1"]))
        .unwrap();
    assert!(!again.contains("opened window"), "{again}");
}

#[test]
fn a_first_look_names_the_apps_other_windows() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().second = Some(String::new());
    let first = engine
        .observe(
            "Editor",
            ObserveOptions {
                window: Some("Doc 2"),
                ..ObserveOptions::default()
            },
        )
        .unwrap();
    assert!(
        first.contains("# Editor also has window \"Doc\" open (name one with window)"),
        "{first}"
    );
    // A later look that shows only what changed doesn't repeat it.
    let again = engine
        .observe(
            "Editor",
            ObserveOptions {
                window: Some("Doc 2"),
                ..ObserveOptions::default()
            },
        )
        .unwrap();
    assert!(!again.contains("also has window"), "{again}");
}

#[test]
fn a_named_window_with_a_newer_one_in_front_says_so() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    // A dialog opens over the window and becomes the app's main window.
    engine.platform().world.borrow_mut().second = Some(String::new());
    let report = engine
        .act("Editor", Some("Doc"), &steps(&["focus t1"]))
        .unwrap();
    assert!(
        report.contains(
            "# Editor has a newer window in front, window \"Doc 2\"; steps here may do nothing"
        ),
        "{report}"
    );
}

#[test]
fn a_dialog_the_app_does_not_make_main_is_reported_and_named_by_an_empty_title() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().dialog = true;
    let report = engine.act("Editor", None, &steps(&["focus t1"])).unwrap();
    assert!(
        report.contains(
            "# Editor has a newer window in front, a window with no title; steps here may do \
             nothing until it is answered (to work there, pass window \"\", an empty name)"
        ),
        "{report}"
    );
    // An empty name, however the agent writes it, is the untitled window
    // and not the first one in the list.
    for name in ["", "\"\"", " "] {
        let (_, window) = engine.target("Editor", Some(name)).unwrap();
        assert_eq!(window.id, 12, "{name:?}");
    }
    let (_, window) = engine.target("Editor", Some("doc")).unwrap();
    assert_eq!(window.id, 7);
}

#[test]
fn drawn_windows_offer_enabled_commands_once_per_menu_context() {
    let fake = Fake::new();
    fake.world.borrow_mut().message = Some("Chapter".into());
    fake.world.borrow_mut().drawn = true;
    let mut engine = Engine::new(fake);
    let first = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert!(first.contains("Tools: Word Count"), "{first}");
    assert!(!first.contains("Revert"));
    assert!(!first.contains("File: New"));
    let again = engine
        .observe(
            "Editor",
            ObserveOptions {
                full: true,
                ..Default::default()
            },
        )
        .unwrap();
    assert!(!again.contains("Word Count"));
    assert_eq!(engine.platform.world.borrow().menu_reads, 1);
    let changed = engine
        .act("Editor", None, &steps(&["type t1 \"Quarterly\""]))
        .unwrap();
    assert!(changed.contains("Tools: Word Count"), "{changed}");
    assert_eq!(engine.platform.world.borrow().menu_reads, 2);
}

#[test]
fn native_and_ordinary_reads_skip_menu_discovery() {
    let mut engine = Engine::new(Fake::new());
    engine.platform.world.borrow_mut().message = Some("Draft".into());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform.world.borrow_mut().drawn = true;
    engine
        .observe_native("Editor", ObserveOptions::default())
        .unwrap();
    assert_eq!(engine.platform.world.borrow().menu_reads, 0);
}

#[test]
fn acts_that_keep_changing_nothing_get_what_the_menus_offer_once() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let offered = "# 2 acts here changed nothing. What Editor's menus offer now (run one with \
                   menu A > B):\nFile: New\nTools: Word Count…\n";
    let first = engine.act("Editor", None, &steps(&["focus t1"])).unwrap();
    assert!(
        first.contains("# no visible change") && !first.contains("menus offer"),
        "{first}"
    );
    // A step that changes something in between doesn't start the count
    // again: a click that flips a value and a key that does nothing come
    // in turns.
    let changed = engine
        .act("Editor", None, &steps(&["type t1 \"Q4\""]))
        .unwrap();
    assert!(!changed.contains("no visible change"), "{changed}");
    let second = engine.act("Editor", None, &steps(&["focus t1"])).unwrap();
    assert!(second.ends_with(offered), "{second}");
    // Said once for a window.
    let third = engine.act("Editor", None, &steps(&["focus t1"])).unwrap();
    assert!(!third.contains("menus offer"), "{third}");
}

#[test]
fn acts_that_only_wait_or_stop_on_an_error_do_not_count_as_changing_nothing() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    for _ in 0..3 {
        let waited = engine.act("Editor", None, &steps(&["wait 1ms"])).unwrap();
        assert!(!waited.contains("menus offer"), "{waited}");
        let stopped = engine.act("Editor", None, &steps(&["click b99"])).unwrap();
        assert!(!stopped.contains("menus offer"), "{stopped}");
    }
}

#[test]
fn a_dialog_that_closes_as_the_next_window_opens_is_followed_there() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().closes_on_save = true;
    engine.platform().world.borrow_mut().reopens = true;
    engine.platform().world.borrow_mut().renamed = true;
    let report = engine
        .act("Editor", Some("Doc"), &steps(&["click b1"]))
        .unwrap();
    assert!(
        report.contains("# window \"Doc\" closed and window \"Next\" opened; this is the new one")
            && report.contains("t1 field \"Name\"")
            && !report.contains("is gone"),
        "{report}"
    );
}

#[test]
fn a_window_that_was_already_open_does_not_replace_one_that_closed() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().closes_on_save = true;
    engine.platform().world.borrow_mut().reopens = true;
    engine.platform().world.borrow_mut().older = true;
    let report = engine
        .act("Editor", Some("Doc"), &steps(&["click b1"]))
        .unwrap();
    assert!(report.contains("window \"Doc\" is gone"), "{report}");
}

#[test]
fn a_click_on_a_plain_name_presses_the_element_called_that() {
    let mut engine = Engine::new(Fake::new());
    engine.act("Editor", None, &steps(&["click Save"])).unwrap();
    assert_eq!(engine.platform().ops(), ["Press(Save)"]);
    let missing = engine
        .act("Editor", None, &steps(&["click Discard"]))
        .unwrap();
    assert!(
        missing.contains("nothing in the window is called \"Discard\""),
        "{missing}"
    );
}

#[test]
fn pick_chooses_from_the_menu_it_opened_not_another_one() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().stray_item = true;
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine
        .act("Editor", None, &steps(&["pick p1 Helvetica"]))
        .unwrap();
    assert_eq!(engine.platform().ops(), ["Press(Font)", "Press(Helvetica)"]);
}

#[test]
fn a_menu_left_open_after_pick_is_closed_so_it_cannot_cover_the_user() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().menu_sticks = true;
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act("Editor", None, &steps(&["pick p1 Helvetica"]))
        .unwrap();
    assert_eq!(
        engine.platform().ops().last().unwrap(),
        "Key { combo: KeyCombo { modifiers: Modifiers { cmd: false, shift: false, alt: false, ctrl: false, function: false }, key: Named(Escape) }, repeat: 1 }"
    );
    assert!(!report.contains("menuitem"), "{report}");
}

#[test]
fn shared_platform_preserves_hover_evidence_without_also_moving() {
    #[allow(clippy::arc_with_non_send_sync)]
    let platform = std::sync::Arc::new(Fake::new());
    let mut engine = Engine::new(platform.clone());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    for (delivery, expected) in [
        (HoverDelivery::Revealed, "hover UI visible"),
        (HoverDelivery::Action, "hover action sent, no response"),
    ] {
        platform.world.borrow_mut().save_hover = Some(delivery);
        let report = engine.act("Editor", None, &steps(&["hover b1"])).unwrap();
        assert!(report.contains(expected), "{report}");
        assert!(platform.ops().is_empty());
    }
    engine
        .act("Editor", None, &steps(&["hover 60,20"]))
        .unwrap();
    assert_eq!(platform.ops().len(), 1);
    assert!(platform.ops()[0].starts_with("Play 1 events"));
}

#[test]
fn help_alone_cannot_authorize_the_step_after_hover() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.platform().world.borrow_mut().save_hover =
        Some(HoverDelivery::HelpOnly("Export\n# fake status".into()));
    let report = engine
        .act("Editor", None, &steps(&["hover b1", "click b1"]))
        .unwrap();
    assert!(report.contains("no input sent"), "{report}");
    assert!(report.contains(r"Export\n# fake status"), "{report}");
    assert!(engine.platform().ops().is_empty(), "{report}");
}

#[test]
fn hover_reports_control_help_separately_from_pointer_delivery() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().ignores_pointer = true;
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine.act("Editor", None, &steps(&["hover b1"])).unwrap();
    assert!(report.contains("no response observed"), "{report}");
    assert!(
        report.contains(r#"b1 help "Save a copy\n# tip "#),
        "{report}"
    );
    assert!(report.contains("…\""), "{report}");
    assert!(!report.contains("\n# tip"));
    let point = engine
        .act("Editor", None, &steps(&["hover 60,20"]))
        .unwrap();
    assert!(!point.contains("help"), "{point}");
}

#[test]
fn a_sent_gesture_with_no_response_does_not_report_settled() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().ignores_pointer = true;
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    for (step, gesture) in [("hover b1", "hover"), ("drag b1 to 300,200", "drag")] {
        let report = engine.act("Editor", None, &steps(&[step])).unwrap();
        assert!(
            report.contains(&format!("{gesture} sent, no response observed")),
            "{report}"
        );
    }
}

#[test]
fn later_steps_keep_the_results_of_earlier_gestures() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().ignores_pointer = true;
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act(
            "Editor",
            None,
            &steps(&["hover b1", "drag b1 to 300,200", "click b1"]),
        )
        .unwrap();
    assert!(report.contains("# 3/3 steps"), "{report}");
    assert!(
        report.contains("# step 1 · hover sent, no response"),
        "{report}"
    );
    assert!(
        report.contains("# step 2 · drag sent, no response"),
        "{report}"
    );
    assert_eq!(report.matches("drag sent").count(), 1, "{report}");
}

#[test]
fn late_events_after_playback_do_not_retrain_the_next_action_wait() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().saves_after_polls = 2;
    let before = engine
        .paces
        .entry(42)
        .or_default()
        .rules(crate::wait::STEP_LIMIT);
    let (_, picture) = engine
        .timeline_with_picture("Editor", None, &["0 move 30,20".into()], 960)
        .unwrap();
    assert!(picture.is_err()); // Fake has no screen.
    assert!(engine.platform().world.borrow().saved);
    let after = engine.paces[&42].rules(crate::wait::STEP_LIMIT);
    assert_eq!(after.reaction, before.reaction);
    assert_eq!(after.quiet, before.quiet);
}

#[test]
fn drag_plays_a_press_glide_and_release_between_the_two_elements() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let report = engine
        .act("Editor", None, &steps(&["drag b1 to 300,200"]))
        .unwrap();
    assert!(report.contains("drag sent, app quiet after"), "{report}");
    assert!(report.contains("effect unverified"), "{report}");
    let ops = engine.platform().ops();
    let play = ops
        .iter()
        .find(|op| op.starts_with("Play"))
        .expect("a drag plays a timeline");
    // Every element of the fake sits at 10,10 sized 100x20: its center is 60,20.
    assert!(play.contains("PointerDown { x: 60.0, y: 20.0"), "{play}");
    assert!(play.contains("PointerUp { x: 300.0, y: 200.0"), "{play}");
}

#[test]
fn a_menu_step_works_on_an_app_with_no_windows() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().windowless = true;
    let report = engine
        .act("Editor", None, &steps(&["menu File > New"]))
        .unwrap();
    assert!(report.starts_with("# 1/1 steps · "), "{report}");
    assert!(report.contains("window \"Doc\""), "{report}");
    assert_eq!(engine.platform().ops(), ["PressMenu(File > New)"]);
}

#[test]
fn other_steps_still_need_a_window() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().windowless = true;
    let error = engine
        .act("Editor", None, &steps(&["menu File > New", "click b1"]))
        .unwrap_err();
    assert!(error.to_string().contains("no open windows"), "{error}");
    assert!(engine.platform().ops().is_empty());
}

#[test]
fn a_menu_that_opens_nothing_says_so() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().windowless = true;
    let report = engine
        .act("Editor", None, &steps(&["menu Edit > Nothing"]))
        .unwrap();
    assert!(report.starts_with("# 0/1 steps · "), "{report}");
    assert!(report.contains("stopped at step 1"), "{report}");
    assert!(
        report.contains("Editor still has no open windows"),
        "{report}"
    );
}

#[test]
fn open_reports_a_new_window_that_becomes_main_on_a_later_poll() {
    let mut engine = Engine::new(Fake::new());
    let panel = |id, title: &str, main| WindowInfo {
        id,
        title: title.into(),
        main,
        ..window()
    };
    let old = panel(7, "Existing", false);
    let new = panel(8, "Opening", false);
    engine.platform().world.borrow_mut().launch_windows = [
        vec![old.clone()],
        vec![old.clone(), new.clone()],
        vec![panel(7, "Existing", true), new],
        vec![old, panel(8, "Ready", true)],
        vec![panel(9, "Later", true)],
    ]
    .into();
    let report = engine.open("Editor", &Default::default()).unwrap();
    assert!(report.contains(r#"window "Ready""#), "{report}");
    assert_eq!(engine.platform().ops(), ["Launch"]);
}

#[test]
fn observe_starts_an_installed_app_named_exactly() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().stopped = true;
    let text = engine.observe("editor", ObserveOptions::default()).unwrap();
    assert!(
        text.starts_with("# started Editor in the background\n# Editor"),
        "{text}"
    );
    assert_eq!(engine.platform().ops(), ["Launch"]);
}

#[test]
fn a_partial_name_never_starts_an_app() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().stopped = true;
    let error = engine
        .observe("Edit", ObserveOptions::default())
        .unwrap_err();
    assert!(error.to_string().contains("isn't running"), "{error}");
    assert!(engine.platform().ops().is_empty());
}

#[test]
fn act_doesnt_start_apps() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().stopped = true;
    let error = engine
        .act("Editor", None, &steps(&["click b1"]))
        .unwrap_err();
    assert!(
        error.to_string().contains("observe Editor starts it"),
        "{error}"
    );
    assert!(engine.platform().ops().is_empty());
}

#[test]
fn locators_act_on_a_window_nobody_observed_and_waits_find_what_appears() {
    let mut engine = Engine::new(Fake::new());
    let report = engine
        .act(
            "Editor",
            None,
            &steps(&[
                r#"type field "Name" "Q4""#,
                r#"click button "save""#,
                r#"wait sheet "Saved""#,
                r#"wait gone button "Save""#,
            ]),
        )
        .unwrap();
    assert!(report.starts_with("# 4/4 steps · "), "{report}");
    assert_eq!(
        engine.platform().ops(),
        ["Type { text: \"Q4\", into: Some(Name) }", "Press(Save)"]
    );
}

#[test]
fn a_locator_that_finds_nothing_says_what_is_there() {
    let mut engine = Engine::new(Fake::new());
    let report = engine
        .act("Editor", None, &steps(&[r#"click button "Export""#]))
        .unwrap();
    assert!(
        report.contains(r#"stopped at step 1 (`click button "Export"`): not found: no button "Export" in the window; it has b1 button "Save""#),
        "{report}"
    );
    assert!(engine.platform().ops().is_empty());
}

#[test]
fn an_index_past_the_last_match_is_not_there() {
    let mut engine = Engine::new(Fake::new());
    let waited = engine
        .act("Editor", None, &steps(&["wait button[2] within 100ms"]))
        .unwrap();
    assert!(waited.contains("still waiting"), "{waited}");
    let gone = engine
        .act(
            "Editor",
            None,
            &steps(&["wait gone button[2] within 100ms"]),
        )
        .unwrap();
    assert!(gone.starts_with("# 1/1 steps"), "{gone}");
}

#[test]
fn a_test_file_runs_its_steps_and_checks_in_a_fresh_session() {
    let mut engine = Engine::new(Fake::new());
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    let run = engine
        .test(
            "# Saves the doc.\napp Editor\ntype field \"Name\" \"Q4\"\nexpect field \"Name\" = \"Q4\"\nclick button \"Save\"\nexpect sheet \"Saved\"\nexpect gone button \"Save\"\n",
            None,
        )
        .unwrap();
    assert!(run.failure.is_none(), "{run:?}");
    assert_eq!((run.ran, run.of), (6, 6));
    // The session the test started with was forgotten, so this is a first look.
    let after = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert!(after.starts_with("# Editor · window"), "{after}");
}

#[test]
fn a_failed_check_says_what_the_window_shows_instead() {
    let mut engine = Engine::new(Fake::new());
    let run = engine
        .test(
            "app Editor\ntype field \"Name\" \"Q4\"\nexpect field \"Name\" = \"Q5\" within 100ms\nclick button \"Save\"\n",
            None,
        )
        .unwrap();
    let failure = run.failure.expect("the check fails");
    assert_eq!(failure.line, 3);
    assert_eq!(
        failure.reason,
        r#"expected = "Q5", but t1 field "Name" = "Q4""#
    );
    assert!(failure.outline.unwrap().contains("b1 button \"Save\""));
    assert_eq!(run.ran, 2);
    assert!(!engine.platform().ops().iter().any(|op| op == "Press(Save)"));
}

#[test]
fn a_test_file_with_a_mistake_runs_nothing() {
    let mut engine = Engine::new(Fake::new());
    let error = engine
        .test("app Editor\nclick b1\n", None)
        .unwrap_err()
        .to_string();
    assert!(error.contains("line 2"), "{error}");
    assert!(engine.platform().ops().is_empty());
}

#[test]
fn an_agents_run_saves_as_a_test_that_replays_in_a_new_session() {
    let mut agent = Engine::new(Fake::new());
    agent.observe("Editor", ObserveOptions::default()).unwrap();
    agent
        .act("Editor", None, &steps(&["type t1 \"Q4\"", "click b1"]))
        .unwrap();
    agent.act("Editor", None, &steps(&["wait e2"])).unwrap();
    let saved = agent.save().unwrap();
    assert_eq!(
        saved,
        "# Saved by hush save. Run it with hush test; add expect lines to check results.\n\
         app Editor\n\
         type field \"Name\" \"Q4\"\n\
         click button \"Save\"\n\
         wait sheet \"Saved\"\n"
    );
    assert!(agent.save().is_err(), "a save takes what it wrote");

    let mut replay = Engine::new(Fake::new());
    let run = replay.test(&saved, None).unwrap();
    assert!(run.failure.is_none(), "{run:?}");
    assert_eq!(
        replay.platform().ops(),
        ["Type { text: \"Q4\", into: Some(Name) }", "Press(Save)"]
    );
}

#[test]
fn a_read_only_app_can_be_observed_but_not_acted_on() {
    let mut engine = Engine::new(Fake::new());
    engine.set_limits(hush_core::Limits::parse("read Editor").unwrap());
    assert!(engine.observe("Editor", ObserveOptions::default()).is_ok());
    let refused = engine
        .act("Editor", None, &steps(&["click b1"]))
        .unwrap_err()
        .to_string();
    assert!(
        refused.contains("Editor is read-only for agents"),
        "{refused}"
    );
    assert!(
        engine
            .script("Editor", "beep", ScriptLanguage::AppleScript)
            .is_err()
    );
    assert!(engine.platform().ops().is_empty());
    assert!(
        engine
            .apps(None)
            .unwrap()
            .contains("Editor · running · read-only")
    );
}

#[test]
fn an_app_off_limits_is_neither_read_nor_started() {
    let fake = Fake::new();
    fake.world.borrow_mut().stopped = true;
    let mut engine = Engine::new(fake);
    engine.set_limits(hush_core::Limits::parse("only Calculator").unwrap());
    let refused = engine
        .observe("Editor", ObserveOptions::default())
        .unwrap_err()
        .to_string();
    assert!(
        refused.contains("Editor is off limits to agents"),
        "{refused}"
    );
    assert!(engine.platform().ops().is_empty(), "it wasn't launched");
}

#[test]
fn limits_turn_scripts_off_since_a_script_can_reach_any_app() {
    let mut engine = Engine::new(Fake::new());
    engine.set_limits(hush_core::Limits::parse("never Messages").unwrap());
    let refused = engine
        .script(
            "Editor",
            "tell application \"Messages\" to quit",
            ScriptLanguage::AppleScript,
        )
        .unwrap_err()
        .to_string();
    assert!(refused.contains("scripts are off"), "{refused}");
    engine.set_limits(hush_core::Limits::default());
    assert!(
        engine
            .script("Editor", "beep", ScriptLanguage::AppleScript)
            .is_ok()
    );
}

#[test]
fn steps_after_one_that_opens_a_window_go_to_that_window() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().opens_on_cmd_n = true;
    let report = engine
        .act(
            "Editor",
            None,
            &steps(&["key cmd+n", "type field \"Name\" \"Q4\""]),
        )
        .unwrap();
    assert!(report.starts_with("# 2/2 steps"), "{report}");
    assert!(
        report.contains("# step 1 opened window \"Doc 2\"; the steps after it ran there"),
        "{report}"
    );
    let world = engine.platform().world.borrow();
    assert_eq!(world.second.as_deref(), Some("Q4"));
    assert_eq!(world.name, "", "the first window wasn't typed into");
}

#[test]
fn a_named_window_keeps_the_batch_even_when_another_opens() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().opens_on_cmd_n = true;
    engine
        .act(
            "Editor",
            Some("Doc"),
            &steps(&["key cmd+n", "type field \"Name\" \"Q4\""]),
        )
        .unwrap();
    let world = engine.platform().world.borrow();
    assert_eq!(world.name, "Q4");
    assert_eq!(world.second.as_deref(), Some(""));
}

#[test]
fn a_tests_movie_follows_its_steps_to_a_window_they_open() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().opens_on_cmd_n = true;
    let run = engine
        .test(
            "app Editor\nkey cmd+n\ntype field \"Name\" \"Q4\"\nexpect field \"Name\" = \"Q5\" within 50ms\n",
            Some("/tmp/never-written.mp4"),
        )
        .unwrap();
    assert!(run.failure.is_some());
    let records: Vec<String> = engine
        .platform()
        .ops()
        .into_iter()
        .filter(|op| op.starts_with("Record"))
        .collect();
    assert_eq!(
        records,
        [
            "RecordStart(7)",
            "RecordCancel(7)",
            "RecordStart(8)",
            "RecordStop(8)"
        ]
    );
}

#[test]
fn captions_show_the_failing_step_and_never_a_secret() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().name = "secret-9".into();
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine.record_start("Editor", None).unwrap();
    engine
        .act(
            "Editor",
            None,
            &steps(&[
                "keep code t1",
                "type t1 \"{code}\"",
                "wait text \"never\" within 50ms",
            ]),
        )
        .unwrap();
    engine.platform().world.borrow_mut().secret_name = true;
    engine.observe("Editor", ObserveOptions::default()).unwrap();
    engine
        .act(
            "Editor",
            None,
            &steps(&[
                "type t1 \"hunter2\"",
                "set t1 \"hunter3\"",
                "click button \"Missing\"",
            ]),
        )
        .unwrap();
    engine
        .record_stop(None, Some("/tmp/never-written.mp4"), true)
        .unwrap();
    let captions = engine.platform().world.borrow().captions.clone();
    assert_eq!(
        captions,
        [
            "keep code field \"Name\"",
            "type field \"Name\" \"{code}\"",
            "wait text \"never\" within 50ms",
            "type password \"Name\" \"••••\"",
            "set password \"Name\" \"••••\"",
            "click button \"Missing\"",
        ]
    );
}

#[test]
fn a_recording_the_agent_started_stays_on_its_window() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().opens_on_cmd_n = true;
    engine.record_start("Editor", None).unwrap();
    engine
        .act(
            "Editor",
            None,
            &steps(&["key cmd+n", "type field \"Name\" \"Q4\""]),
        )
        .unwrap();
    engine
        .record_stop(None, Some("/tmp/never-written.mp4"), false)
        .unwrap();
    let records: Vec<String> = engine
        .platform()
        .ops()
        .into_iter()
        .filter(|op| op.starts_with("Record"))
        .collect();
    assert_eq!(records, ["RecordStart(7)", "RecordStop(7)"]);
}

#[test]
fn a_lane_that_gives_the_agent_its_own_window_moves_the_batch_there() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().opens_on_cmd_n = true;
    let report = engine
        .act(
            "Editor",
            Some("Doc"),
            &steps(&["lane", "type field \"Name\" \"Q4\""]),
        )
        .unwrap();
    assert!(
        report.contains("# step 1 opened window \"Doc 2\"; the steps after it ran there"),
        "{report}"
    );
    let world = engine.platform().world.borrow();
    assert_eq!(world.second.as_deref(), Some("Q4"));
    assert_eq!(world.name, "", "the user's window wasn't typed into");
}

#[test]
fn focusing_on_an_element_shows_its_whole_text() {
    let mut engine = Engine::new(Fake::new());
    let long = format!("{}END", "word ".repeat(40));
    engine.platform().world.borrow_mut().name = long.clone();
    let outline = engine.observe("Editor", ObserveOptions::default()).unwrap();
    assert!(!outline.contains("END"), "the outline cuts it: {outline}");
    let part = ObserveOptions {
        focus: Some(hush_core::Ref::parse("t1").unwrap()),
        ..ObserveOptions::default()
    };
    let focused = engine.observe("Editor", part).unwrap();
    assert!(focused.contains(long.trim()), "{focused}");
    assert!(focused.contains("t1 "), "the same ref: {focused}");
}

#[test]
fn test_reuses_its_shells_window_but_does_not_release_it_to_other_agents() {
    use std::sync::Arc;
    let leases = Arc::new(crate::Leases::default());
    let platform = Fake::new();
    let mut shell = Engine::new(platform.clone());
    shell.share_windows(leases.holder("shell"));
    shell.claim(&app(), &window()).unwrap();
    shell.idle();
    let mut test = shell.for_test();
    test.claim(&app(), &window()).unwrap();
    test.idle();
    drop(test);
    let mut other = Engine::new(platform);
    other.share_windows(leases.holder("other"));
    assert!(other.claim(&app(), &window()).is_err());
    drop(shell);
    other.claim(&app(), &window()).unwrap();
}

#[test]
fn delayed_non_main_dialog_gets_input_then_returns_to_its_parent() {
    let mut engine = Engine::new(Fake::new());
    let report = engine
        .act(
            "Editor",
            Some("Doc"),
            &steps(&["key cmd+o", "wait-dialog", "key enter", "type done"]),
        )
        .unwrap();
    assert!(report.contains("# 4/4"), "{report}");
    assert_eq!(engine.platform().world.borrow().received, [7, 12, 7]);
    assert!(
        report.contains("returned to") && !report.contains("opened window"),
        "{report}"
    );
}

#[test]
fn conditional_steps_are_checked_skipped_and_saved() {
    let mut engine = Engine::new(Fake::new());
    let absent = r#"if-present button "Sav" then click button "Save""#;
    let present = r#"if-present button "Save" then click button "Save""#;
    assert!(
        engine
            .act(
                "Editor",
                None,
                &steps(&[present, r#"if-present button "X" then bogus"#])
            )
            .is_err()
    );
    assert!(engine.platform().ops().is_empty());
    let report = engine
        .act("Editor", None, &steps(&[absent, present, "wait-dialog"]))
        .unwrap();
    assert!(
        report.contains("# 3/3") && report.contains("skipped"),
        "{report}"
    );
    assert_eq!(engine.platform().ops().len(), 1);
    let saved = engine.save().unwrap();
    assert!(saved.contains(absent) && saved.contains(present), "{saved}");
    assert!(hush_core::test_file::parse(&saved).is_ok());
}

#[test]
fn guarded_missing_field_hides_the_value_in_the_failure() {
    let mut engine = Engine::new(Fake::new());
    let report = engine
        .act(
            "Editor",
            None,
            &steps(&[r#"if-present button "Save" then set-exact field "PIN" 128712"#]),
        )
        .unwrap();
    assert!(
        report.contains("edit field") && !report.contains("128712"),
        "{report}"
    );
}

#[test]
fn file_panels_require_approval_for_the_actual_button_and_never_replay_the_opener() {
    let mut engine = Engine::new(Fake::new());
    engine.set_limits(hush_core::Limits::parse("confirm Editor: Attach").unwrap());
    let report = engine
        .act(
            "Editor",
            None,
            &steps(&["click Save", r#"choose-file "/tmp/file one""#]),
        )
        .unwrap();
    assert!(
        report.contains("asked before") && report.contains("Attach"),
        "{report}"
    );
    assert_eq!(engine.platform().ops(), ["Press(Save)"]);
    let report = engine
        .act(
            "Editor",
            None,
            &steps(&[r#"confirm choose-file "/tmp/file one""#]),
        )
        .unwrap();
    assert!(report.contains("file panel closed"), "{report}");
    assert_eq!(
        engine.platform().ops(),
        ["Press(Save)", "file /tmp/file one"]
    );
}
