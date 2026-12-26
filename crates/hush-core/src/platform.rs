//! The one interface every OS backend implements. The engine above it is
//! the same on every platform; only these calls differ.

use std::hash::Hash;

use crate::key::KeyCombo;
use crate::menus::MenuEntry;
use crate::model::{AppInfo, Image, Rect, Snapshot, WindowInfo};
use crate::settle::Activity;
use crate::step::Button;
use crate::timeline::{Played, Timed};

/// An operation the platform carries out on the target app only. Every
/// variant must leave the user's front app, focus, pointer and clipboard
/// alone; a platform that can't do that for some app returns an error.
#[derive(Debug)]
pub enum Op<'a, H> {
    /// Move the window to the platform's off-screen lane.
    Lane,
    /// Put the window back where it was before `Lane`.
    Unlane,
    /// Give the window to the user, on their screen, for an `ask`: unlike
    /// `Unlane`, also for a window of an app opened for the agent, which the
    /// agent asked the user to take over.
    HandOver,
    Press(&'a H),
    ShowMenu(&'a H),
    SetValue(&'a H, &'a str),
    Focus(&'a H),
    /// Focus the element, and fail unless it took the focus, so keys sent
    /// next can't land on whatever held it before.
    TakeFocus(&'a H),
    SelectText(&'a H, &'a str),
    Paste(&'a H, &'a str),
    Select(&'a H),
    ScrollIntoView(&'a H),
    /// Type text, into an element if given, else wherever the app's focus is.
    Type {
        text: &'a str,
        into: Option<&'a H>,
    },
    Key {
        combo: KeyCombo,
        repeat: u16,
    },
    /// A menu bar item by its titles, like `["File", "Export", "PDF…"]`.
    Menu(&'a [String]),
    /// A pointer click at window-relative points, without moving the pointer.
    Click {
        x: f64,
        y: f64,
        button: Button,
        count: u8,
    },
    /// Scroll at window-relative points by lines (positive is down/right).
    Scroll {
        x: f64,
        y: f64,
        dx: i32,
        dy: i32,
    },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ScriptLanguage {
    AppleScript,
    JavaScript,
}

/// What an app is opened with.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Opening {
    /// Arguments for the app's process (files to open, flags).
    pub args: Vec<String>,
    /// Environment variables for the app's process.
    pub env: Vec<(String, String)>,
    /// Start another copy even when the app is running.
    pub new_instance: bool,
}

/// Evidence from a single hover. A move or accepted accessibility action
/// alone does not establish that the view reacted.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum HoverDelivery {
    Pointer,
    Action,
    Revealed,
    /// No input was sent. A dependent step must not run.
    HelpOnly(String),
}

/// The ordinary one-move path for platforms without a control action.
pub fn pointer_hover<P: Platform + ?Sized>(
    platform: &P,
    app: &AppInfo,
    window: &WindowInfo,
    at: Option<(f64, f64)>,
) -> Result<HoverDelivery> {
    let (x, y) =
        at.ok_or_else(|| Error::Unsupported("this control has no hover position".into()))?;
    platform.play(
        app,
        window,
        &[Timed {
            at: std::time::Duration::ZERO,
            input: crate::Input::PointerMove { x, y },
        }],
    )?;
    Ok(HoverDelivery::Pointer)
}

pub trait Platform {
    /// The platform's reference to one element. Equal handles must mean the
    /// same live element.
    type Handle: Clone + Eq + Hash;

    /// Running apps, plus installed ones when `query` is given.
    fn apps(&self, query: Option<&str>) -> Result<Vec<AppInfo>>;

    /// The app's windows, main window first.
    fn windows(&self, app: &AppInfo) -> Result<Vec<WindowInfo>>;

    fn read(&self, app: &AppInfo, window: &WindowInfo) -> Result<Snapshot<Self::Handle>>;

    /// Read native controls without adding labels inferred from window pixels.
    fn read_native(&self, app: &AppInfo, window: &WindowInfo) -> Result<Snapshot<Self::Handle>> {
        self.read(app, window)
    }

    /// Accessibility event counts for the app. Watching starts on the first
    /// call and continues for the life of the platform.
    fn activity(&self, app: &AppInfo) -> Activity;

    fn perform(&self, app: &AppInfo, window: &WindowInfo, op: Op<'_, Self::Handle>) -> Result<()>;

    /// Complete an already-open native file panel. Check the actual
    /// button against the session's confirmation policy before pressing.
    fn file_panel(
        &self,
        _app: &AppInfo,
        _window: &WindowInfo,
        _path: &str,
        _save: bool,
        _check: &dyn Fn(&str) -> Result<()>,
    ) -> Result<()> {
        Err(Error::Unsupported(
            "native file selection is available on macOS".into(),
        ))
    }

    /// A JPEG of the window, or a window-relative region of it, at most
    /// `max_width` pixels wide.
    fn capture(&self, window: &WindowInfo, region: Option<Rect>, max_width: u32) -> Result<Image>;

    fn script(&self, app: &AppInfo, source: &str, language: ScriptLanguage) -> Result<String>;

    /// Every item of the app's menu bar, in menu order.
    fn menus(&self, _app: &AppInfo) -> Result<Vec<MenuEntry>> {
        Err(Error::Unsupported(
            "this platform can't list menus yet".into(),
        ))
    }

    /// Returns once the app takes steps. An app can need a moment after a
    /// platform first reaches into it; waited for here, before a step's
    /// reaction is timed, the wait doesn't count as the app's.
    fn ready_for_steps(&self, _app: &AppInfo) {}

    /// Shows a minimized window where the user can't see it, so calls can
    /// read it and work in it; the platform minimizes it again once they
    /// stop. A platform that can't says so, and the window stays as it is.
    fn show_out_of_sight(&self, _app: &AppInfo, _window: &WindowInfo) -> Result<()> {
        Err(Error::Unsupported(
            "this platform can't show a minimized window out of sight".into(),
        ))
    }

    /// Starts an installed app in the background: it opens behind the
    /// user's front app and doesn't take focus.
    fn launch(&self, _app: &AppInfo) -> Result<()> {
        Err(Error::Unsupported(
            "this platform can't start apps yet".into(),
        ))
    }

    /// Starts an app in the background as `launch` does, with arguments and
    /// environment for its process.
    fn open(&self, app: &AppInfo, opening: &Opening) -> Result<()> {
        if *opening == Opening::default() {
            self.launch(app)
        } else {
            Err(Error::Unsupported(
                "this platform can't open apps with arguments yet".into(),
            ))
        }
    }

    /// Presses a menu bar command (`["File", "New"]`) of an app that has no
    /// window to act in, as `Op::Menu` does for one that has.
    fn press_menu(&self, _app: &AppInfo, _path: &[String]) -> Result<()> {
        Err(Error::Unsupported(
            "this platform can't press menus without a window yet".into(),
        ))
    }

    /// Starts recording the window to a movie, without touching the user's
    /// screen. Returns an id for `record_stop`.
    fn record_start(&self, _window: &WindowInfo) -> Result<u64> {
        Err(Error::Unsupported("this platform can't record yet".into()))
    }

    /// Stops recording `id` and writes the movie to `out`, with an agent
    /// cursor drawn from `marks` and labelled `label` (none when empty), and
    /// `captions` along the bottom. Returns a line saying what was written.
    fn record_stop(
        &self,
        _id: u64,
        _marks: &[crate::cursor::Mark],
        _captions: &[crate::caption::Caption],
        _label: &str,
        _out: &std::path::Path,
    ) -> Result<String> {
        Err(Error::Unsupported("this platform can't record yet".into()))
    }

    /// Stops recording `id` and throws its frames away.
    fn record_cancel(&self, _id: u64) {}

    /// Prefer an explicit hover action where native movement is unavailable.
    /// Only a reference supplies a handle. Coordinates are relative to the window.
    fn hover(
        &self,
        app: &AppInfo,
        window: &WindowInfo,
        _handle: Option<&Self::Handle>,
        at: Option<(f64, f64)>,
    ) -> Result<HoverDelivery> {
        pointer_hover(self, app, window, at)
    }

    /// Help supplied by the control, even when its tooltip isn't visible.
    fn help(&self, _handle: &Self::Handle) -> Option<String> {
        None
    }

    /// Whether the element was read from the window's pixels, so that only
    /// the pointer and the keyboard reach it.
    fn read_by_sight(&self, _handle: &Self::Handle) -> bool {
        false
    }

    /// Plays `events` on their schedule from now, on the target app only,
    /// and says how late each one was posted.
    fn play(&self, _app: &AppInfo, _window: &WindowInfo, _events: &[Timed]) -> Result<Played> {
        Err(Error::Unsupported(
            "this platform can't play timelines yet".into(),
        ))
    }
}

/// One platform shared by several engines (one engine per session).
impl<P: Platform> Platform for std::sync::Arc<P> {
    type Handle = P::Handle;

    fn apps(&self, query: Option<&str>) -> Result<Vec<AppInfo>> {
        (**self).apps(query)
    }
    fn windows(&self, app: &AppInfo) -> Result<Vec<WindowInfo>> {
        (**self).windows(app)
    }
    fn read(&self, app: &AppInfo, window: &WindowInfo) -> Result<Snapshot<Self::Handle>> {
        (**self).read(app, window)
    }
    fn read_native(&self, app: &AppInfo, window: &WindowInfo) -> Result<Snapshot<Self::Handle>> {
        (**self).read_native(app, window)
    }
    fn file_panel(
        &self,
        app: &AppInfo,
        window: &WindowInfo,
        path: &str,
        save: bool,
        check: &dyn Fn(&str) -> Result<()>,
    ) -> Result<()> {
        (**self).file_panel(app, window, path, save, check)
    }
    fn activity(&self, app: &AppInfo) -> Activity {
        (**self).activity(app)
    }
    fn perform(&self, app: &AppInfo, window: &WindowInfo, op: Op<'_, Self::Handle>) -> Result<()> {
        (**self).perform(app, window, op)
    }
    fn capture(&self, window: &WindowInfo, region: Option<Rect>, max_width: u32) -> Result<Image> {
        (**self).capture(window, region, max_width)
    }
    fn script(&self, app: &AppInfo, source: &str, language: ScriptLanguage) -> Result<String> {
        (**self).script(app, source, language)
    }
    fn menus(&self, app: &AppInfo) -> Result<Vec<MenuEntry>> {
        (**self).menus(app)
    }
    fn press_menu(&self, app: &AppInfo, path: &[String]) -> Result<()> {
        (**self).press_menu(app, path)
    }
    fn ready_for_steps(&self, app: &AppInfo) {
        (**self).ready_for_steps(app);
    }
    fn show_out_of_sight(&self, app: &AppInfo, window: &WindowInfo) -> Result<()> {
        (**self).show_out_of_sight(app, window)
    }
    fn launch(&self, app: &AppInfo) -> Result<()> {
        (**self).launch(app)
    }
    fn open(&self, app: &AppInfo, opening: &Opening) -> Result<()> {
        (**self).open(app, opening)
    }
    fn hover(
        &self,
        app: &AppInfo,
        window: &WindowInfo,
        handle: Option<&Self::Handle>,
        at: Option<(f64, f64)>,
    ) -> Result<HoverDelivery> {
        (**self).hover(app, window, handle, at)
    }
    fn help(&self, handle: &Self::Handle) -> Option<String> {
        (**self).help(handle)
    }
    fn read_by_sight(&self, handle: &Self::Handle) -> bool {
        (**self).read_by_sight(handle)
    }
    fn play(&self, app: &AppInfo, window: &WindowInfo, events: &[Timed]) -> Result<Played> {
        (**self).play(app, window, events)
    }
    fn record_start(&self, window: &WindowInfo) -> Result<u64> {
        (**self).record_start(window)
    }
    fn record_cancel(&self, id: u64) {
        (**self).record_cancel(id)
    }
    fn record_stop(
        &self,
        id: u64,
        marks: &[crate::cursor::Mark],
        captions: &[crate::caption::Caption],
        label: &str,
        out: &std::path::Path,
    ) -> Result<String> {
        (**self).record_stop(id, marks, captions, label, out)
    }
}

/// Errors are read by a model, so each says what happened and, where it
/// helps, what to do next.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Error {
    NotFound(String),
    /// An OS permission is missing. Says which one and where to grant it.
    Permission(String),
    /// The platform can't do this for this app without disturbing the user.
    Unsupported(String),
    /// A ref that no longer exists, or a window that closed.
    Stale(String),
    Failed(String),
}

impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let (kind, message) = match self {
            Error::NotFound(m) => ("not found", m),
            Error::Permission(m) => ("permission needed", m),
            Error::Unsupported(m) => ("unsupported", m),
            Error::Stale(m) => ("stale", m),
            Error::Failed(m) => ("failed", m),
        };
        write!(f, "{kind}: {message}")
    }
}

impl std::error::Error for Error {}

pub type Result<T> = std::result::Result<T, Error>;
