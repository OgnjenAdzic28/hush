//! Reads real apps through AT-SPI. Ignored by default: they need a desktop
//! session with an accessibility bus and the apps installed. The Linux CI
//! job runs them headlessly (Xvfb plus a private D-Bus session):
//!
//! ```sh
//! xvfb-run -a dbus-run-session -- cargo test -p hush-linux -- --ignored --test-threads=1
//! ```
#![cfg(target_os = "linux")]

use std::process::{Child, Command};
use std::time::{Duration, Instant};

use hush_core::platform::HoverDelivery;
use hush_core::{
    AppInfo, Error, OutlineOptions, Platform, RefTable, Role, States, View, approx_tokens,
};
use hush_linux::LinuxPlatform;

/// Kills the app when the test ends, pass or fail.
struct Launched(Child);

impl Drop for Launched {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

/// Starts `command` and waits until it shows a window on the bus.
fn launch(platform: &LinuxPlatform, command: &str) -> (Launched, AppInfo) {
    // Connecting turns accessibility on, which some toolkits only check as
    // they start, so connect first.
    platform.apps(None).unwrap();
    let child = Launched(
        Command::new(command)
            .spawn()
            .unwrap_or_else(|e| panic!("can't start {command}: {e}")),
    );
    let info = wait_for_app(platform, child.0.id());
    (child, info)
}

fn wait_for_app(platform: &LinuxPlatform, pid: u32) -> AppInfo {
    // Waits on an observable condition: the app's window appearing on the
    // accessibility bus. A cold GTK start under Xvfb takes 1 to 3 s in CI.
    let deadline = Instant::now() + Duration::from_secs(20);
    loop {
        let apps = platform.apps(None).unwrap();
        if let Some(app) = apps.into_iter().find(|a| a.pid == Some(pid)) {
            return app;
        }
        assert!(Instant::now() < deadline, "pid {pid} never showed a window");
        std::thread::sleep(Duration::from_millis(100));
    }
}

/// Reads the app's main window, prints its outline and timing, and returns
/// the snapshot's roles and names.
fn observe(platform: &LinuxPlatform, app: &AppInfo) -> Vec<(Role, String)> {
    let windows = platform.windows(app).unwrap();
    let window = windows.first().expect("a window");
    let started = Instant::now();
    let snapshot = platform.read(app, window).unwrap();
    let first = started.elapsed();
    let started = Instant::now();
    platform.read(app, window).unwrap();
    let repeat = started.elapsed();
    let (view, _) = View::build(
        &snapshot,
        &mut RefTable::default(),
        &OutlineOptions::default(),
    );
    let text = view.render();
    println!(
        "{}: {} elements, read in {first:?} (repeat {repeat:?}), outline ~{} tokens\n{text}",
        app.name,
        snapshot.nodes.len(),
        approx_tokens(&text),
    );
    snapshot
        .nodes
        .iter()
        .map(|n| (n.role, n.name.clone()))
        .collect()
}

#[test]
#[ignore]
fn reads_a_gtk3_window() {
    let platform = LinuxPlatform::new();
    let (_app, info) = launch(&platform, "gtk3-widget-factory");
    let nodes = observe(&platform, &info);
    assert!(nodes.len() > 30, "only {} elements", nodes.len());
    assert!(nodes.iter().any(|(r, _)| *r == Role::Button));
    assert!(nodes.iter().any(|(r, _)| r.is_text_input()));
    assert!(nodes.iter().any(|(r, _)| *r == Role::CheckBox));
}

#[test]
#[ignore]
fn desktop_hover_reads_help_without_pressing_the_default_action() {
    // Load the same GTK runtime as widget-factory. An explicit description
    // keeps this independent of which controls ship tooltips in each distro.
    let platform = LinuxPlatform::new();
    platform.apps(None).unwrap();
    let script = r#"
from ctypes import CDLL, c_void_p
gtk = CDLL("libgtk-3.so.0")
gtk.gtk_init(None, None)
gtk.gtk_window_new.restype = c_void_p
gtk.gtk_check_button_new_with_label.restype = c_void_p
gtk.gtk_widget_get_accessible.restype = c_void_p
window = c_void_p(gtk.gtk_window_new(0))
box = c_void_p(gtk.gtk_check_button_new_with_label(b"Updates"))
gtk.gtk_container_add(window, box)
control = c_void_p(gtk.gtk_widget_get_accessible(box))
gtk.atk_object_set_description(control, b"Receive a weekly summary")
gtk.gtk_widget_show_all(window)
gtk.gtk_main()
"#;
    let child = Launched(
        Command::new("python3")
            .args(["-c", script])
            .spawn()
            .unwrap(),
    );
    let app = wait_for_app(&platform, child.0.id());
    let window = platform.windows(&app).unwrap().remove(0);
    let checkbox = || {
        platform
            .read(&app, &window)
            .unwrap()
            .nodes
            .into_iter()
            .find(|node| node.role == Role::CheckBox)
            .expect("a checkbox")
    };
    let target = checkbox();
    let at = target.frame.map(|frame| frame.center());
    assert_eq!(
        platform
            .hover(&app, &window, Some(&target.handle), at)
            .unwrap(),
        HoverDelivery::HelpOnly("Receive a weekly summary".into())
    );
    assert!(matches!(
        platform.hover(&app, &window, None, at),
        Err(Error::Unsupported(_))
    ));
    assert!(!checkbox().states.has(States::CHECKED));
}

#[test]
#[ignore]
fn reads_a_gtk4_window() {
    let platform = LinuxPlatform::new();
    let (_app, info) = launch(&platform, "gnome-calculator");
    let nodes = observe(&platform, &info);
    // The keypad's digits are buttons named by their digit.
    for digit in ["1", "7", "9"] {
        assert!(
            nodes
                .iter()
                .any(|(r, n)| *r == Role::Button && n.as_str() == digit),
            "no button {digit}"
        );
    }
}

#[test]
#[ignore]
fn finds_installed_apps_by_name() {
    let platform = LinuxPlatform::new();
    let apps = platform.apps(Some("calc")).unwrap();
    assert!(
        apps.iter()
            .any(|a| a.pid.is_none() && a.name.to_lowercase().contains("calc")),
        "{apps:?}"
    );
}
