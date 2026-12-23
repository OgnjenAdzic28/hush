//! The macOS platform: reads windows through Accessibility and acts on apps
//! without taking focus from the user. Compiles to nothing on other systems.

#[cfg(target_os = "macos")]
mod act;
#[cfg(target_os = "macos")]
mod apps;
#[cfg(target_os = "macos")]
mod ax;
#[cfg(target_os = "macos")]
mod caption_art;
#[cfg(target_os = "macos")]
mod capture;
#[cfg(target_os = "macos")]
mod cf;
#[cfg(target_os = "macos")]
mod cursor_art;
#[cfg(target_os = "macos")]
mod hover;
#[cfg(target_os = "macos")]
mod keys;
#[cfg(target_os = "macos")]
mod lane;
#[cfg(target_os = "macos")]
mod libreoffice;
#[cfg(target_os = "macos")]
mod menu;
#[cfg(target_os = "macos")]
mod permissions;
#[cfg(target_os = "macos")]
mod platform;
#[cfg(target_os = "macos")]
mod play;
#[cfg(target_os = "macos")]
mod pointer;
#[cfg(target_os = "macos")]
mod private;
#[cfg(target_os = "macos")]
mod read;
#[cfg(target_os = "macos")]
mod record;
#[cfg(target_os = "macos")]
mod roles;
#[cfg(target_os = "macos")]
mod script;
#[cfg(target_os = "macos")]
mod seen;
#[cfg(target_os = "macos")]
mod server;
#[cfg(target_os = "macos")]
mod vision;
#[cfg(target_os = "macos")]
mod watch;
#[cfg(target_os = "macos")]
mod windows;
#[cfg(target_os = "macos")]
mod workspace;

#[cfg(target_os = "macos")]
pub use ax::Element;
#[cfg(target_os = "macos")]
pub use permissions::{Permissions, host_app, permissions, sandboxed};
#[cfg(target_os = "macos")]
pub use platform::MacPlatform;
#[cfg(target_os = "macos")]
pub use seen::Handle;

/// Sends the windows this process moved to the lane back. For a process
/// that is about to exit without dropping its platform (a signal).
#[cfg(target_os = "macos")]
pub fn release_lane() {
    lane::release();
}

/// Makes the lane display in a child process run from `program` (the
/// `hush` binary, with the `lane-display` command), so it can be removed
/// when the lane empties; see `lane/helper.rs`.
#[cfg(target_os = "macos")]
pub fn use_lane_program(program: std::path::PathBuf) {
    lane::use_program(program);
}

/// The `lane-display` command: holds the lane display until stdin closes.
#[cfg(target_os = "macos")]
pub fn serve_lane_display() -> hush_core::Result<()> {
    lane::serve_display()
}

/// The window at the back of the user's screen, for a live test to open
/// its fixture behind: one opened in front would cover what the person
/// using the Mac is doing.
#[cfg(target_os = "macos")]
#[doc(hidden)]
pub fn back_window() -> Option<u32> {
    server::windows(server::Which::OnScreen)
        .iter()
        .rfind(|window| window.is_document_sized())
        .map(|window| window.id)
}

/// Gives the calling (main) thread to its run loop for good. A process
/// serving sessions on other threads calls this, so work that must happen on
/// the main thread (AppleScript) runs there, and NSWorkspace, which posts on
/// the main run loop only, reports app launches and switches (see
/// `workspace`). The main run loop also drains the main dispatch queue.
#[cfg(target_os = "macos")]
pub fn serve_main_thread() -> ! {
    SERVES_MAIN.store(true, std::sync::atomic::Ordering::Relaxed);
    loop {
        // SAFETY: the default mode constant is always set.
        let mode = unsafe { objc2_core_foundation::kCFRunLoopDefaultMode };
        // The main queue keeps the main run loop from finishing when idle.
        objc2_core_foundation::CFRunLoop::run_in_mode(mode, 1e10, false);
    }
}

/// Set once `serve_main_thread` runs: only then do NSWorkspace's launch
/// reports arrive (see `workspace`).
#[cfg(target_os = "macos")]
static SERVES_MAIN: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

#[cfg(target_os = "macos")]
pub(crate) fn serves_main_thread() -> bool {
    SERVES_MAIN.load(std::sync::atomic::Ordering::Relaxed)
}

#[cfg(target_os = "macos")]
#[doc(hidden)]
pub fn hover_marker(wait_for: Option<u32>) -> Option<(u32, u64)> {
    // On timeout leave the window number available for the app. The
    // host can take a sample later during Accessibility discovery.
    if let Some(id) = wait_for
        && !lane::wait(std::time::Duration::from_millis(500), || {
            server::owner(id).is_some()
        })
    {
        return None;
    }
    private::hover_marker()
}
