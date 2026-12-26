//! `hush_core::Platform` for macOS.

use std::collections::{HashMap, HashSet};
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::{Duration, Instant};

use hush_core::platform::{HoverDelivery, pointer_hover};
use hush_core::timeline::Input;
use hush_core::{
    Activity, AppInfo, Error, Image, MenuEntry, Op, Opening, Platform, Played, Rect, Result, Role,
    ScriptLanguage, Snapshot, Timed, WindowInfo,
};

use crate::ax::{self, Element};
use crate::script;
use crate::seen::{self, Handle};
use crate::watch::Watcher;
use crate::{act, apps, capture, menu, play, read, windows};

/// How long one accessibility call may block on an app that isn't
/// answering. Long enough for a busy app, short enough that a hung one
/// fails a step instead of the whole session.
const AX_TIMEOUT_SECONDS: f32 = 1.5;

/// How long a just-launched app may take to start answering Accessibility.
/// Calculator and TextEdit answer about 0.3 s after `open -g` returns.
const STARTING_LIMIT: Duration = Duration::from_secs(10);

/// One platform serves every session in the process, each on its own
/// thread, so its state sits behind locks held only for map lookups.
#[derive(Debug)]
pub struct MacPlatform {
    watcher: Watcher,
    /// Window elements by window id with their app's pid, refreshed for one
    /// app on each of its `windows` calls.
    windows: Mutex<HashMap<u64, (i32, Element)>>,
    /// Windows on other Spaces found without `AXWindows`.
    off_space: Mutex<windows::Known>,
    /// Chromium and Electron apps whose web content was switched on.
    web_enabled: Mutex<HashSet<i32>>,
    /// Windows whose first read waited for a page's tree (`read_with_page`).
    pages_awaited: Mutex<HashSet<u64>>,
    /// Apps whose web content this process switched on, and when: steps
    /// hold off until `WEB_READY` after that (`when_web_takes_steps`).
    web_switched: Mutex<std::collections::HashMap<i32, Instant>>,
    /// One lock per app for input: two sessions acting on the same app take
    /// turns, so their clicks and keys never interleave. Different apps run
    /// at the same time.
    acting: Mutex<HashMap<i32, Arc<Mutex<()>>>>,
}

/// Locks `mutex`, ignoring poisoning: a session that panicked mid-call left
/// at worst a stale cache entry, which the next refresh replaces.
fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
}

/// True once the app answers. A hung app fails only after the whole
/// timeout; one that fails at once is still starting up (just launched), so
/// that one is asked again until it answers or `STARTING_LIMIT` passes.
fn answers_once_started(app: &Element) -> bool {
    let deadline = Instant::now() + STARTING_LIMIT;
    let hung = Duration::from_secs_f32(AX_TIMEOUT_SECONDS / 2.0);
    loop {
        let asked = Instant::now();
        if app.responding() {
            return true;
        }
        if asked.elapsed() >= hung || Instant::now() >= deadline {
            return false;
        }
        // An app that is starting has nothing to wait on yet: no
        // notification fires when it begins answering, so ask again soon.
        std::thread::sleep(Duration::from_millis(50));
    }
}

fn not_responding(app: &AppInfo) -> Error {
    Error::Failed(format!(
        "{} isn't responding: it didn't answer Accessibility within {AX_TIMEOUT_SECONDS} s",
        app.name
    ))
}

impl MacPlatform {
    /// Fails with a permission error, naming the setting, when this process
    /// isn't allowed to use Accessibility.
    pub fn new() -> Result<MacPlatform> {
        if !ax::trusted() && crate::permissions::sandboxed() {
            return Err(Error::Permission(
                "Hush is running inside a sandbox, which hides Accessibility. Run hush outside it: \
                 in Codex, `hush setup` adds a rule that lets hush commands out of the sandbox; \
                 elsewhere, allow hush to run unsandboxed."
                    .into(),
            ));
        }
        if !ax::trusted() {
            return Err(Error::Permission(
                "Hush needs Accessibility access. Turn it on for the app running Hush (your terminal \
                 or agent) in System Settings > Privacy & Security > Accessibility."
                    .into(),
            ));
        }
        Element::system_wide().set_timeout(AX_TIMEOUT_SECONDS);
        Ok(MacPlatform {
            watcher: Watcher::start(),
            windows: Mutex::default(),
            off_space: Mutex::default(),
            web_enabled: Mutex::default(),
            pages_awaited: Mutex::default(),
            web_switched: Mutex::default(),
            acting: Mutex::default(),
        })
    }

    fn app_element(app: &AppInfo) -> Result<Element> {
        let pid = app
            .pid
            .ok_or_else(|| Error::NotFound(format!("{} isn't running", app.name)))?;
        Ok(Element::application(pid as i32))
    }

    /// Chromium and Electron build the accessibility tree of their web
    /// content only for assistive apps that ask for it, so a first read sees
    /// little more than the window buttons. `AXManualAccessibility` asks for
    /// it without the side effect of `AXEnhancedUserInterface` (window moves
    /// by other tools animate). The tree builds in the background; the first
    /// read of each window waits for it (`read_with_page`).
    fn enable_web_content(&self, app: &AppInfo) {
        let Some(pid) = app.pid.map(|p| p as i32) else {
            return;
        };
        if !lock(&self.web_enabled).insert(pid) || !apps::is_chromium(app) {
            return;
        }
        self.watcher.watch(pid);
        // Chromium Embedded Framework apps (Spotify) only know the older
        // switch, so it is the fallback.
        let app_element = Element::application(pid);
        if act::set_flag(&app_element, "AXManualAccessibility").is_err() {
            let _ = act::set_flag(&app_element, "AXEnhancedUserInterface");
        }
        lock(&self.web_switched).insert(pid, Instant::now());
    }

    /// Waits until an app whose web content was just switched on takes
    /// steps.
    ///
    /// For about two seconds after the switch, Chromium has a tree to read
    /// but drops what is asked of it: a press through Accessibility
    /// reported success and the page never saw it. Measured with Electron
    /// 43 on macOS 27.2, pressing a button every 0.25 s from the switch:
    /// the presses 1.3, 1.5 and 1.9 s after it were lost, and all 11 from
    /// 2.2 s on landed. Hush hears none of the app's events that early (its
    /// observer is still registering), so this is a wait by the clock, once
    /// per app. An agent that reads first and acts a few seconds later never
    /// waits.
    fn when_web_takes_steps(&self, app: &AppInfo) {
        let Some(pid) = app.pid.map(|p| p as i32) else {
            return;
        };
        let Some(switched) = lock(&self.web_switched).get(&pid).copied() else {
            return;
        };
        if let Some(left) = WEB_READY.checked_sub(switched.elapsed()) {
            std::thread::sleep(left);
        }
        lock(&self.web_switched).remove(&pid);
    }

    /// Reads a window of a Chromium or Electron app, waiting the first time
    /// for its page's tree.
    ///
    /// The tree isn't there when the switch returns: the page's element
    /// appears a moment later and fills over the next ones. A read before
    /// that saw a window with only its title bar buttons, and the agent got
    /// text read from pixels for an app with a full tree (2 of 3 first reads
    /// of an Electron 43 app, macOS 27.2). The app's creation events can't
    /// say when it is done, since Hush hears them only once its observer is
    /// registered, which takes seconds while an Electron app is launching.
    /// So the window is read again until it has a page and two reads in a
    /// row find it the same size.
    ///
    /// A window that shows no page within `PAGE_LIMIT` (one with native
    /// views only) waits once; later reads of it don't. One the user can't
    /// see goes to the lane first (`out_of_sight`).
    fn read_with_page(
        &self,
        app: &AppInfo,
        window: &WindowInfo,
        element: &Element,
        menus: Vec<String>,
    ) -> std::result::Result<Snapshot<Element>, crate::ax::Unresponsive> {
        let mut snapshot = read::window(app, window, element, menus.clone())?;
        if !apps::is_chromium(app) || !lock(&self.pages_awaited).insert(window.id) {
            return Ok(snapshot);
        }
        let pages = |snapshot: &Snapshot<Element>| {
            snapshot
                .nodes
                .iter()
                .enumerate()
                .filter(|(_, node)| node.role == Role::WebArea)
                .map(|(index, _)| snapshot.children(index).len())
                .sum::<usize>()
        };
        // A covered page doesn't draw, and a page that doesn't draw builds
        // no tree either (Spotify, read first while covered, stayed a window
        // of three buttons however long the wait).
        if pages(&snapshot) == 0 {
            let _ = self.out_of_sight(app, window, element, false);
        }
        let deadline = Instant::now() + PAGE_LIMIT;
        let mut size = None;
        while Instant::now() < deadline {
            let now = (pages(&snapshot) > 0).then_some(snapshot.nodes.len());
            if now.is_some() && now == size {
                break;
            }
            size = now;
            std::thread::sleep(PAGE_POLL);
            snapshot = read::window(app, window, element, menus.clone())?;
        }
        Ok(snapshot)
    }

    fn window_element(&self, app: &AppInfo, window: &WindowInfo) -> Result<Element> {
        if let Some((_, element)) = lock(&self.windows).get(&window.id) {
            return Ok(element.clone());
        }
        self.windows(app)?;
        lock(&self.windows)
            .get(&window.id)
            .map(|(_, element)| element.clone())
            .ok_or_else(|| Error::Stale(format!("window \"{}\" is gone", window.title)))
    }

    /// Before a step on `window`: takes it to the lane when it only half
    /// works where it is and the user can't see it there (see
    /// `lane::borrow`), and returns the window as the step should see it,
    /// at the place it is now.
    ///
    /// Two cases, both measured on macOS 27.2. A Chromium or Electron window
    /// that other windows cover stops drawing, and holds scrolling, presses
    /// and what keys change until it draws again. A hidden app ignores the
    /// pointer and, when it is Chromium, keys too (`input`: the step sends
    /// either). The focused window of the app in front is the one the
    /// user is looking at, so it stays, covered or not.
    fn out_of_sight(
        &self,
        app: &AppInfo,
        window: &WindowInfo,
        element: &Element,
        input: bool,
    ) -> Result<WindowInfo> {
        let pid = app.pid.map_or(0, |p| p as i32);
        let chromium = apps::is_chromium(app);
        let stalled = || {
            if window.minimized {
                return false;
            }
            // The window the user is in stays. Another window of the app
            // they are in is borrowed like any other, and comes back when
            // they go to it (`lane::window_focused`).
            // When the app doesn't say which window that is, none of its
            // windows is taken.
            if crate::private::front_pid() == Some(pid)
                && Element::application(pid)
                    .element("AXFocusedWindow")
                    .is_none_or(|focused| &focused == element)
            {
                return false;
            }
            if apps::is_hidden(pid) {
                return input || chromium;
            }
            chromium
                && u32::try_from(window.id)
                    .is_ok_and(|id| crate::server::covered(id, &crate::lane::user_screens()))
        };
        if !crate::lane::used(pid, element) && stalled() {
            // When the lane can't take it (no display could be made, or the
            // app moved the window back), the step still runs where the
            // window is, as it did before windows were borrowed.
            let _ = crate::lane::borrow(pid, element, || {
                let listed = self.windows(app)?;
                let cache = lock(&self.windows);
                Ok(listed
                    .iter()
                    .filter_map(|info| cache.get(&info.id).map(|(_, element)| element.clone()))
                    .collect())
            });
        }
        // In the lane, another window there may lie over it.
        if chromium
            && crate::lane::holds(element)
            && let Ok(id) = u32::try_from(window.id)
        {
            crate::lane::uncover(pid, element, id);
        }
        // The engine's frame is from its last listing; the window may have
        // gone to the lane or come back since.
        let mut window = window.clone();
        if let Some(at) = element
            .value("AXPosition")
            .ok()
            .and_then(|v| crate::cf::point(&v))
        {
            window.frame.x = at.x;
            window.frame.y = at.y;
        }
        Ok(window)
    }

    /// Held for the whole of one action or timeline on the app.
    fn acting_on(&self, app: &AppInfo) -> Arc<Mutex<()>> {
        let pid = app.pid.map_or(0, |p| p as i32);
        Arc::clone(lock(&self.acting).entry(pid).or_default())
    }

    fn read_window(
        &self,
        app: &AppInfo,
        window: &WindowInfo,
        pixels: bool,
    ) -> Result<Snapshot<Handle>> {
        let element = self.window_element(app, window)?;
        if let Some(pid) = app.pid {
            self.watcher.watch(pid as i32);
        }
        let menus = read::menu_titles(&Self::app_element(app)?);
        let snapshot = self
            .read_with_page(app, window, &element, menus)
            .map_err(|_| not_responding(app))?;
        // A window that just closed still answers for a moment, as an
        // element with no role and nothing in it. GnuCash's Reconcile dialog
        // read that way after its OK, and the agent was told its pixels
        // couldn't be read instead of that the window was gone.
        let is_window = snapshot
            .nodes
            .first()
            .is_some_and(|root| root.role == Role::Window);
        // GTK hides a dialog it is done with instead of destroying it, so
        // the server still lists it: an element with no role and nothing in
        // it, for a window that isn't on any screen, is gone too. GnuCash's
        // "Save changes" dialog read that way after its answer.
        let empty = snapshot.nodes.len() <= 1
            && snapshot
                .nodes
                .first()
                .is_none_or(|root| root.role == Role::Other);
        if (!is_window && !on_server(window, crate::server::Which::All))
            || (empty && !on_server(window, crate::server::Which::OnScreen))
        {
            lock(&self.windows).remove(&window.id);
            return Err(Error::Stale(format!("window \"{}\" is gone", window.title)));
        }
        Ok(seen::wrap(snapshot, pixels.then_some(window)))
    }
}

impl Drop for MacPlatform {
    fn drop(&mut self) {
        crate::lane::release();
    }
}

/// How long a window's first read waits for a page's tree: it took 0.2 to
/// 0.5 s to appear in an Electron 43 app.
const PAGE_LIMIT: Duration = Duration::from_millis(1500);
/// How long after its web content is switched on an app takes steps (see
/// `when_web_takes_steps`): lost at 1.9 s, landed from 2.2 s.
const WEB_READY: Duration = Duration::from_millis(2500);
/// How long between the reads of that wait. A read of a small window takes
/// about 10 ms.
const PAGE_POLL: Duration = Duration::from_millis(30);

/// How long `/usr/bin/open` may take to answer. It returns once the app's
/// process has started, not when it has finished launching: 0.2 s as a
/// rule, a few seconds for a cold start of a large app.
const OPEN_LIMIT: Duration = Duration::from_secs(15);

impl Platform for MacPlatform {
    type Handle = Handle;

    fn help(&self, handle: &Handle) -> Option<String> {
        match handle {
            Handle::Ax(element) => element.string("AXHelp"),
            Handle::Seen(_) => None,
        }
    }

    fn read_by_sight(&self, handle: &Handle) -> bool {
        matches!(handle, Handle::Seen(_))
    }

    fn apps(&self, query: Option<&str>) -> Result<Vec<AppInfo>> {
        let mut found = apps::running();
        // From now on, windows these apps open anywhere are caught.
        for pid in found.iter().filter_map(|app| app.pid) {
            self.watcher.watch_windows(pid as i32);
        }
        if let Some(query) = query {
            let wanted = query.to_lowercase();
            found.retain(|app| {
                app.name.to_lowercase().contains(&wanted)
                    || app.id.as_deref().is_some_and(|id| id.contains(&wanted))
            });
            for installed in apps::installed(query) {
                if !found.iter().any(|app| app.path == installed.path) {
                    found.push(installed);
                }
            }
        }
        Ok(found)
    }

    fn windows(&self, app: &AppInfo) -> Result<Vec<WindowInfo>> {
        self.enable_web_content(app);
        let pid = app.pid.map_or(0, |p| p as i32);
        self.watcher.watch_windows(pid);
        let created = self.watcher.take_created(pid);
        // Listing is many round trips to the app, so it works on a copy of
        // this app's entries: a slow app never holds up other sessions.
        let mut known: windows::Known = lock(&self.off_space)
            .iter()
            .filter(|((owner, _), _)| *owner == pid)
            .map(|(key, element)| (*key, element.clone()))
            .collect();
        // Every call starts here. A hung app would otherwise wait out the
        // timeout once per listing route and then report "no open windows";
        // one quick read (well under a millisecond for a live app) fails it
        // in a single timeout with the real reason.
        let app_element = Self::app_element(app)?;
        if !answers_once_started(&app_element) {
            return Err(not_responding(app));
        }
        let listed = windows::list(&app_element, pid, created, &mut known);
        {
            let mut off_space = lock(&self.off_space);
            off_space.retain(|(owner, _), _| *owner != pid);
            off_space.extend(known);
        }
        match listed.as_slice() {
            [] => {}
            [(window, _)] => crate::hover::opened(app, pid, Some(window.id)),
            _ => crate::hover::opened(app, pid, None),
        }
        let frames: Vec<Rect> = listed
            .iter()
            .filter(|(info, _)| !info.minimized)
            .map(|(info, _)| info.frame)
            .collect();
        crate::lane::keep_agents_in(pid, &frames);
        let mut cache = lock(&self.windows);
        cache.retain(|_, (owner, _)| *owner != pid);
        Ok(listed
            .into_iter()
            .map(|(info, element)| {
                cache.insert(info.id, (pid, element));
                info
            })
            .collect())
    }

    fn read(&self, app: &AppInfo, window: &WindowInfo) -> Result<Snapshot<Handle>> {
        self.read_window(app, window, true)
    }

    fn read_native(&self, app: &AppInfo, window: &WindowInfo) -> Result<Snapshot<Handle>> {
        self.read_window(app, window, false)
    }

    fn activity(&self, app: &AppInfo) -> Activity {
        match app.pid {
            Some(pid) => {
                self.watcher.watch(pid as i32);
                self.watcher.activity(pid as i32)
            }
            None => Activity::default(),
        }
    }

    fn perform(&self, app: &AppInfo, window: &WindowInfo, op: Op<'_, Handle>) -> Result<()> {
        if matches!(op, Op::Lane | Op::Unlane | Op::HandOver) {
            let pid = app
                .pid
                .map(|p| p as i32)
                .ok_or_else(|| Error::NotFound(format!("{} isn't running", app.name)))?;
            let element = self.window_element(app, window)?;
            if matches!(op, Op::HandOver) {
                return crate::lane::restore(pid, &element);
            }
            if matches!(op, Op::Unlane) {
                // An app Hush opened for an agent has no place on the user's
                // screen: put back there, its window showed to them (an agent
                // stuck on a calendar's editor ran unlane in a bench trial).
                if crate::workspace::is_agents(pid) {
                    return Err(Error::Unsupported(format!(
                        "{} was opened for you, so its windows stay off the user's screen; \
                         unlane is for windows of the user's own apps. To see more of the \
                         window, scroll inside it or use see",
                        app.name
                    )));
                }
                return crate::lane::restore(pid, &element);
            }
            // One of the user's apps showing on their screen: the agent gets
            // a window of its own instead of theirs (see `lane::own`).
            if crate::workspace::is_users(pid)
                && !apps::is_hidden(pid)
                && !crate::lane::holds(&element)
            {
                return crate::lane::give_own(pid, &app.name, || {
                    let covered = u32::try_from(window.id)
                        .is_ok_and(|id| crate::server::covered(id, &crate::lane::user_screens()));
                    if !covered {
                        return Err(Error::Unsupported(format!(
                            "{} has one window and the user can see it, so it stays on \
                             their screen; steps on it work where it is",
                            app.name
                        )));
                    }
                    crate::lane::borrow(pid, &element, || Ok(Vec::new()))
                });
            }
            crate::lane::park(pid, &element, || {
                let listed = self.windows(app)?;
                let cache = lock(&self.windows);
                Ok(listed
                    .iter()
                    .filter_map(|info| cache.get(&info.id).map(|(_, element)| element.clone()))
                    .collect())
            })?;
            crate::lane::resume_after_lane(pid);
            return Ok(());
        }
        let window_element = self.window_element(app, window)?;
        // In case the engine didn't ask (`ready_for_steps`); it returns at
        // once when it did.
        self.when_web_takes_steps(app);
        let window = &self.out_of_sight(app, window, &window_element, needs_key_window(&op))?;
        let target = act::Target {
            app,
            window,
            window_element: &window_element,
        };
        let acting = self.acting_on(app);
        let _turn = lock(&acting);
        let pid = app.pid.map_or(0, |p| p as i32);
        if needs_key_window(&op) {
            crate::lane::check_keyboard(app, &window_element)?;
        }
        let op = seen::to_ax(op)?;
        crate::lane::watch_dialogs(pid, || act::perform(&target, op))
    }

    fn file_panel(
        &self,
        app: &AppInfo,
        window: &WindowInfo,
        path: &str,
        save: bool,
        check: &dyn Fn(&str) -> Result<()>,
    ) -> Result<()> {
        let acting = self.acting_on(app);
        let _turn = lock(&acting);
        let element = self.window_element(app, window)?;
        crate::lane::check_keyboard(app, &element)?;
        let pid = app.pid.ok_or_else(|| Error::Stale("app closed".into()))? as i32;
        crate::lane::watch_dialogs(pid, || {
            crate::panel::complete(pid, &element, path, save, check)
        })
    }

    fn capture(&self, window: &WindowInfo, region: Option<Rect>, max_width: u32) -> Result<Image> {
        let id = u32::try_from(window.id).map_err(|_| {
            Error::Unsupported("this window has no window-server id to capture".into())
        })?;
        capture::window(id, window.frame, region, max_width)
    }

    fn ready_for_steps(&self, app: &AppInfo) {
        self.when_web_takes_steps(app);
    }

    fn show_out_of_sight(&self, app: &AppInfo, window: &WindowInfo) -> Result<()> {
        let pid = app
            .pid
            .map(|p| p as i32)
            .ok_or_else(|| Error::NotFound(format!("{} isn't running", app.name)))?;
        let element = self.window_element(app, window)?;
        crate::lane::show(pid, &element)
    }

    fn launch(&self, app: &AppInfo) -> Result<()> {
        self.open(app, &Opening::default())
    }

    fn open(&self, app: &AppInfo, opening: &Opening) -> Result<()> {
        // `open -g` has Launch Services start the app without activating
        // it. Started as our child instead, an app can activate itself.
        // Some activate themselves anyway once they have launched, so the
        // app is an agent's from here on (see `workspace`).
        let mut open = std::process::Command::new("/usr/bin/open");
        open.arg("-g");
        // Not hidden (`-j`): an app launched hidden can skip part of its own
        // launch (BenchLab never finished setting up until it was shown), so
        // it is hidden once it has launched instead (see `workspace`). An app
        // that is already running (perhaps the user's, opening a file) isn't
        // the agent's.
        let is_running = || {
            crate::apps::running().into_iter().any(|other| {
                other.pid.is_some()
                    && ((app.path.is_some() && other.path == app.path)
                        || (app.id.is_some() && other.id == app.id)
                        || (app.path.is_none() && app.id.is_none() && other.name == app.name))
            })
        };
        let running = is_running();
        let starting = opening.new_instance || !running;
        if opening.new_instance {
            open.arg("-n");
        }
        for (name, value) in &opening.env {
            open.arg("--env").arg(format!("{name}={value}"));
        }
        match (&app.path, &app.id) {
            (Some(path), _) => open.args(["-a", path]),
            (None, Some(id)) => open.args(["-b", id]),
            (None, None) => open.args(["-a", &app.name]),
        };
        // A Chromium-family app builds its pages' accessibility trees from
        // the start when told to at launch. Asked afterwards, Chrome and
        // Electron build them too, but a Chromium Embedded Framework app
        // never does: Spotify stayed a window of three buttons, read by
        // sight, and had its whole page with this switch (macOS 27.2).
        let chromium = starting && apps::is_chromium(app);
        if chromium || !opening.args.is_empty() {
            open.arg("--args");
            if chromium {
                open.args(web_switches(opening));
            }
            open.args(&opening.args);
        }
        let mut launch = if !chromium && !running {
            crate::hover::starting(app)
        } else {
            None
        };
        // Another client (or the user) may have opened the same app while
        // we waited to measure it. Do not claim that process or a future one.
        if starting && !chromium && !opening.new_instance && is_running() {
            launch = None;
        } else if starting && crate::serves_main_thread() {
            if !chromium {
                crate::vision::prewarm();
            }
            crate::workspace::expect_agents(app);
            crate::lane::prepare();
        }
        let failed = |why: &dyn std::fmt::Display| {
            Error::Failed(format!("couldn't start {}: {why}", app.name))
        };
        let child = open
            .stdin(std::process::Stdio::null())
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::piped())
            .spawn()
            .map_err(|e| failed(&e))?;
        let open_pid = child.id();
        // `open` usually answers in 0.2 s, but twice in about 200 bench
        // launches it never did, though the app had started: a sample showed
        // Hush still reading its output a minute later. The wait is bounded,
        // on another thread, because reading that output is what blocks.
        let (sender, receiver) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let _ = sender.send(child.wait_with_output());
        });
        match receiver.recv_timeout(OPEN_LIMIT) {
            Ok(Ok(output)) if output.status.success() => {
                if let Some(launch) = launch {
                    launch.await_window();
                }
                Ok(())
            }
            Ok(Ok(output)) => Err(failed(&String::from_utf8_lossy(&output.stderr).trim())),
            Ok(Err(e)) => Err(failed(&e)),
            Err(_) => {
                // The caller waits for the app's window next and says if
                // none came, so a launch that did happen isn't reported as
                // a failure.
                let _ = std::process::Command::new("/bin/kill")
                    .args(["-KILL", &open_pid.to_string()])
                    .output();
                Ok(())
            }
        }
    }

    fn press_menu(&self, app: &AppInfo, path: &[String]) -> Result<()> {
        let app_element = Self::app_element(app)?;
        let acting = self.acting_on(app);
        let _turn = lock(&acting);
        crate::lane::watch_dialogs(app.pid.unwrap_or(0) as i32, || {
            menu::press_path(&app_element, path)
        })
    }

    fn menus(&self, app: &AppInfo) -> Result<Vec<MenuEntry>> {
        menu::catalog(&Self::app_element(app)?)
    }

    fn hover(
        &self,
        app: &AppInfo,
        window: &WindowInfo,
        handle: Option<&Handle>,
        at: Option<(f64, f64)>,
    ) -> Result<HoverDelivery> {
        if app
            .pid
            .is_some_and(|pid| matches!(crate::input::in_front(pid as i32), Ok(false)))
            && !apps::is_chromium(app)
            && !matches!(handle, Some(Handle::Seen(_)))
        {
            let window_element = self.window_element(app, window)?;
            let target = act::Target {
                app,
                window,
                window_element: &window_element,
            };
            let pointer = target.pointer()?;
            if crate::hover::region(pointer.pid, pointer.window).is_none() || at.is_none() {
                let acting = self.acting_on(app);
                let _turn = lock(&acting);
                crate::pointer::check(&pointer)?;
                let control = match handle {
                    Some(Handle::Ax(element)) => Some(element.clone()),
                    _ => at.and_then(|point| crate::alternate::hit(&target, pointer.pid, point)),
                };
                if let Some(element) = control
                    && let Some(delivery) =
                        crate::alternate::show(&element, &window_element, &pointer)?
                {
                    return Ok(delivery);
                }
            }
        }
        pointer_hover(self, app, window, at)
    }

    fn play(&self, app: &AppInfo, window: &WindowInfo, events: &[Timed]) -> Result<Played> {
        let window_element = self.window_element(app, window)?;
        self.when_web_takes_steps(app);
        let window = &self.out_of_sight(app, window, &window_element, true)?;
        let target = act::Target {
            app,
            window,
            window_element: &window_element,
        };
        let acting = self.acting_on(app);
        let _turn = lock(&acting);
        crate::lane::check_keyboard(app, &window_element)?;
        // A press may start a drag-and-drop, whose drop goes to the window
        // on top at the drop point.
        if events
            .iter()
            .any(|e| matches!(e.input, Input::PointerDown { .. }))
        {
            crate::lane::to_top(&window_element)?;
        }
        if events.is_empty() {
            return play::play(&target, events);
        }
        crate::lane::watch_dialogs(app.pid.unwrap_or(0) as i32, || play::play(&target, events))
    }

    fn record_start(&self, window: &WindowInfo) -> Result<u64> {
        let id = u32::try_from(window.id).map_err(|_| {
            Error::Unsupported("this window has no window-server id to record".into())
        })?;
        crate::record::start(id, window.frame)
    }

    fn record_cancel(&self, id: u64) {
        crate::record::cancel(id);
    }

    fn record_stop(
        &self,
        id: u64,
        marks: &[hush_core::cursor::Mark],
        captions: &[hush_core::caption::Caption],
        label: &str,
        out: &std::path::Path,
    ) -> Result<String> {
        crate::record::stop(id, marks, captions, label, out)
    }

    fn script(&self, _app: &AppInfo, source: &str, language: ScriptLanguage) -> Result<String> {
        match language {
            ScriptLanguage::AppleScript => script::apple_script(source),
            ScriptLanguage::JavaScript => script::javascript(source),
        }
    }
}

// Every session in the process shares one platform.
const _: () = {
    const fn shared<T: Send + Sync>() {}
    shared::<MacPlatform>();
};

/// Steps that reach a window through the app's key window: AppKit hands
/// keys, pointer input and menu commands of the active app to it. The rest
/// are Accessibility actions on one element.
fn needs_key_window<H>(op: &Op<'_, H>) -> bool {
    matches!(
        op,
        Op::Type { .. }
            | Op::Key { .. }
            | Op::Menu(_)
            | Op::Click { .. }
            | Op::Scroll { .. }
            | Op::Focus(_)
            | Op::SelectText(..)
            | Op::Paste(..)
            | Op::TakeFocus(_)
    )
}

/// Whether the window server still has the window, anywhere or on a screen.
fn on_server(window: &WindowInfo, which: crate::server::Which) -> bool {
    crate::server::windows(which)
        .iter()
        .any(|w| u64::from(w.id) == window.id)
}

mod web;
use web::web_switches;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn drawing_switch_respects_the_profile_and_argument_boundary() {
        let mut opening = Opening::default();
        let draws = |opening: &Opening| {
            web_switches(opening).any(|s| s == "--disable-backgrounding-occluded-windows")
        };
        for args in [
            vec!["--user-data-dir="],
            vec!["--", "--user-data-dir=/tmp/profile"],
            vec!["--user-data-directory=other"],
        ] {
            opening.args = args.into_iter().map(String::from).collect();
            assert!(!draws(&opening));
        }
        opening.args = vec!["--user-data-dir=/tmp/temp profile".into()];
        assert!(draws(&opening));
        opening
            .args
            .push("--disable-backgrounding-occluded-windows".into());
        assert!(!draws(&opening));
    }

    #[test]
    fn ordinary_launches_keep_the_power_default() {
        let mut opening = Opening::default();
        assert_eq!(
            web_switches(&opening).collect::<Vec<_>>(),
            ["--force-renderer-accessibility"]
        );
        opening.new_instance = true;
        opening.args = vec![
            "--force-renderer-accessibility=complete".into(),
            "--".into(),
            "--disable-backgrounding-occluded-windows".into(),
        ];
        assert_eq!(
            web_switches(&opening).collect::<Vec<_>>(),
            ["--disable-backgrounding-occluded-windows"]
        );
        opening.args.remove(1);
        assert!(web_switches(&opening).next().is_none());
    }
}
