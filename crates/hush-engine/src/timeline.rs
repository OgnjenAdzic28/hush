//! Playing a timeline on a window (see `hush_core::timeline`).

use hush_core::{Platform, Result, timeline};

use crate::{Engine, wait};
use hush_core::{AppInfo, Error, Image, WindowInfo};

impl<P: Platform> Engine<P> {
    /// Plays the events of `lines` on the window and reports how many ran,
    /// for how long and how close to their times. The window isn't read
    /// afterwards; observe it to see the result.
    pub fn timeline(
        &mut self,
        app: &str,
        window: Option<&str>,
        lines: &[String],
    ) -> Result<String> {
        let result = self.play_timeline(app, window, lines);
        self.idle();
        result.map(|(report, _, _)| report)
    }

    /// A capture failure must leave the playback report intact. Otherwise
    /// a caller might repeat input that already reached the window.
    pub fn timeline_with_picture(
        &mut self,
        app: &str,
        window: Option<&str>,
        lines: &[String],
        width: u32,
    ) -> Result<(String, Result<(Image, f64)>)> {
        let result = self
            .play_timeline(app, window, lines)
            .map(|(report, app, window)| {
                // Start the bounded wait after the final event. A long timeline
                // can outlast the entire reaction window.
                // Use a copy. The clock missed the input, so trailing events
                // cannot teach us how quickly the app reacted.
                let mut pace = self
                    .paces
                    .get(&app.pid.unwrap_or(0))
                    .copied()
                    .unwrap_or_default();
                wait::begin(&self.platform, &app, &pace).finish(&self.platform, &app, &mut pace);
                let picture = self.platform.windows(&app).and_then(|windows| {
                    let current = windows
                        .into_iter()
                        .find(|w| w.id == window.id)
                        .ok_or_else(|| Error::Stale("timeline window closed".into()))?;
                    self.capture_scaled(&current, None, width)
                });
                (report, picture)
            });
        self.idle();
        result
    }

    fn play_timeline(
        &mut self,
        app: &str,
        window: Option<&str>,
        lines: &[String],
    ) -> Result<(String, AppInfo, WindowInfo)> {
        let events = timeline::parse(lines).map_err(hush_core::Error::Failed)?;
        let (app, window) = self.target(app, window)?;
        self.limits.check(&app, hush_core::Access::Act)?;
        self.claim(&app, &window)?;
        let length = events.last().map(|e| e.at).unwrap_or_default();
        let played = self.platform.play(&app, &window, &events)?;
        Ok((format!("# {}\n", played.summary(length)), app, window))
    }
}
