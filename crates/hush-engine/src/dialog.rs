//! Wait for a sheet on the current window or a newly created dialog.
//! A new key window by itself is not proof that a dialog opened.
use crate::{Engine, Platform};
use hush_core::{AppInfo, Error, Result, Role, WindowInfo};
use std::{
    collections::HashSet,
    thread,
    time::{Duration, Instant},
};

impl<P: Platform> Engine<P> {
    pub(crate) fn wait_dialog(
        &self,
        app: &AppInfo,
        parent: &WindowInfo,
        before: &HashSet<u64>,
    ) -> Result<WindowInfo> {
        let deadline = Instant::now() + hush_core::step::DEFAULT_WAIT;
        loop {
            let view = self.platform.read_native(app, parent)?;
            if view.nodes.iter().any(|n| n.role == Role::Sheet)
                || view.nodes.first().is_some_and(|n| n.role == Role::Dialog)
            {
                return Ok(parent.clone());
            }
            let windows = self.platform.windows(app)?;
            let mut opened = windows
                .iter()
                .filter(|w| !w.minimized && !before.contains(&w.id));
            if let Some(child) = opened.next() {
                // Without a parent link only a single document and a single
                // new modal are unambiguous. Never borrow another document.
                if opened.next().is_some()
                    || windows
                        .iter()
                        .any(|w| !w.minimized && w.id != child.id && w.id != parent.id)
                {
                    return Err(Error::Failed(
                        "can't identify the dialog's parent; name the dialog explicitly".into(),
                    ));
                }
                if self
                    .platform
                    .read_native(app, child)?
                    .nodes
                    .first()
                    .is_some_and(|n| n.role == Role::Dialog)
                {
                    return Ok(child.clone());
                }
            }
            if Instant::now() >= deadline {
                return Err(Error::Failed(
                    "no attached sheet or new dialog appeared".into(),
                ));
            }
            // Poll silent panels at the same cadence as a condition wait.
            thread::sleep(Duration::from_millis(50));
        }
    }
}
