//! Resolve each step against the read that proved the previous one. A failed
//! read after dispatch is uncertain, so the caller must never replay the batch.

use super::{Mirror, OUTLINE_BUDGET, key, native::exact};
use crate::Engine;
use hush_core::plan::{self, Action, Goal};
use hush_core::{
    Access, AppInfo, Button, Error, Platform, Result, States, Step, Target, WindowInfo,
};
use std::collections::hash_map::Entry;
use std::time::Instant;

impl<P: Platform> Engine<P> {
    /// A bounded plan for one running app and one exact window. No opening,
    /// changing windows, interpolation or confirmation overrides.
    pub fn plan(&mut self, app: &str, title: &str, steps: &[String]) -> Result<String> {
        let result = self.checked_plan(app, title, steps);
        self.idle();
        result
    }

    fn checked_plan(&mut self, query: &str, title: &str, steps: &[String]) -> Result<String> {
        if !(1..=8).contains(&steps.len()) {
            return Err(Error::Failed("plan needs 1 to 8 steps".into()));
        }
        let mut actions = Vec::new();
        for (i, text) in steps.iter().enumerate() {
            let action = Action::parse(text).ok_or_else(|| {
                Error::Failed(format!("invalid plan step {}: {}", i + 1, plan::SYNTAX))
            })?;
            if assignment(&action) && actions.iter().any(|a: &Action| a.target == action.target) {
                return Err(Error::Failed("assign each control only once".into()));
            }
            actions.push(action);
        }

        let mut apps = self.platform.apps(None)?.into_iter().filter(|a| {
            a.pid.is_some()
                && (a.name == query
                    || a.id.as_deref() == Some(query)
                    || a.pid == query.parse().ok())
        });
        let (Some(app), None) = (apps.next(), apps.next()) else {
            return Err(Error::NotFound(
                "expected one exact running app name, id or pid".into(),
            ));
        };
        self.limits.check(&app, Access::Read)?;
        self.limits.check(&app, Access::Act)?;
        let mut window = self.plan_window(&app, title)?;
        self.claim(&app, &window)?;
        let mut skipped = 0;
        self.plan_read(&app, &window)?;
        for (i, action) in actions.iter().enumerate() {
            let stopped = |phase: &str, error: Error| {
                Error::Failed(format!(
                    "{i}/{} steps verified ({skipped} already satisfied). Stopped at step {} {phase}: {error}",
                    steps.len(),
                    i + 1
                ))
            };
            let mirror = self.mirror(&app, &window);
            let step = resolve(action, mirror)
                .and_then(|step| {
                    if let Some(ref step) = step {
                        crate::confirm::check(&self.limits, &app, step, mirror, false, &steps[i])?;
                    }
                    Ok(step)
                })
                .map_err(|e| stopped("before action", e))?;
            if let Some(step) = step {
                if self.recording.is_some() {
                    crate::record::caption(
                        &mut self.recording,
                        key(&app, &window),
                        Instant::now(),
                        steps[i].clone(),
                    );
                }
                self.run(&app, &window, &step, &mut false, true)
                    .and_then(|_| {
                        // An explicitly predicted title change must still belong to
                        // the same OS window. Never resolve the next step by title.
                        if let Goal::Window(title) = &action.goal {
                            window.title.clone_from(title);
                        }
                        self.plan_read(&app, &window)
                    })
                    .and_then(|_| verify(action, self.mirror(&app, &window)))
                    .map_err(|e| {
                        stopped(
                            "during action or verification (may have run, observe before retry)",
                            e,
                        )
                    })?;
            } else {
                skipped += 1;
            }
        }
        let mirror = self
            .mirrors
            .get_mut(&key(&app, &window))
            .expect("read above");
        // A later edit can reset an earlier one. Navigation checkpoints, on
        // the other hand, need not still be visible on the final screen.
        for (i, action) in actions.iter().enumerate().filter(|(_, a)| assignment(a)) {
            verify(action, mirror).map_err(|e| Error::Failed(format!(
                "all steps ran or were already satisfied, but final check of step {} failed: {e}. Observe before retry", i + 1
            )))?;
        }
        mirror.mark_seen();
        Ok(format!(
            "# {0}/{0} steps verified · {skipped} already satisfied\n{1}",
            steps.len(),
            mirror.current.render_within(OUTLINE_BUDGET)
        ))
    }

    fn plan_window(&self, app: &AppInfo, title: &str) -> Result<WindowInfo> {
        let windows = self.platform.windows(app)?;
        let mut matches = windows.iter().filter(|w| w.title == title);
        if let (Some(window), None) = (matches.next(), matches.next())
            && !window.minimized
            && !windows.iter().any(|w| w.main && w.id != window.id)
        {
            return Ok(window.clone());
        }
        Err(Error::Stale(
            "expected one available main window with that exact title".into(),
        ))
    }

    fn plan_read(&mut self, app: &AppInfo, window: &WindowInfo) -> Result<()> {
        let snapshot = self.read_mode(app, window, true)?;
        if snapshot.app.pid != app.pid
            || snapshot.window.id != window.id
            || snapshot.window.title != window.title
            || self.plan_window(app, &window.title)?.id != window.id
        {
            return Err(Error::Stale("plan window changed".into()));
        }
        match self.mirrors.entry(key(app, window)) {
            Entry::Vacant(entry) => {
                entry.insert(Mirror::new(snapshot, &self.options));
            }
            Entry::Occupied(entry) => entry.into_mut().update(snapshot, &self.options),
        }
        Ok(())
    }
}

fn assignment(action: &Action) -> bool {
    matches!(action.goal, Goal::Value { .. } | Goal::Checked(_))
}

fn resolve<H: Clone + Eq + std::hash::Hash>(
    action: &Action,
    mirror: &Mirror<H>,
) -> Result<Option<Step>> {
    let (r, node) = exact(mirror, action.target.role, &action.target.name)?;
    if let Some(why) = mirror.behind_sheet(r) {
        return Err(Error::Stale(why));
    }
    if let Goal::Window(title) = &action.goal {
        if mirror.snapshot().window.title == *title {
            return Err(Error::Stale(
                "expected window title already present, button not pressed".into(),
            ));
        }
    } else if let Goal::Appears(proof, _) = &action.goal {
        if mirror.snapshot().nodes.iter().any(|n| {
            n.role == proof.role && n.name.trim() == proof.name.trim() && action.satisfied(n)
        }) {
            return Err(Error::Stale(
                "expected result already present, button not pressed".into(),
            ));
        }
    } else if action.satisfied(node) {
        return Ok(None);
    }
    if let Goal::Value { value, from } = &action.goal {
        if from.is_some() && &node.value != from {
            return Err(Error::Stale(
                "field no longer has the expected value".into(),
            ));
        }
        return Ok(Some(Step::Set {
            r,
            value: value.clone(),
        }));
    }
    if node.states.has(States::MIXED) {
        return Err(Error::Stale("control has mixed state".into()));
    }
    Ok(Some(Step::Click {
        target: Target::Ref(r),
        button: Button::Left,
        count: 1,
    }))
}

fn verify<H: Clone + Eq + std::hash::Hash>(action: &Action, mirror: &Mirror<H>) -> Result<()> {
    let proof = match &action.goal {
        Goal::Window(title) if *title == mirror.snapshot().window.title => return Ok(()),
        Goal::Appears(proof, _) => proof,
        _ => &action.target,
    };
    let (_, node) = exact(mirror, proof.role, &proof.name)?;
    if !action.satisfied(node) {
        return Err(Error::Stale("expected state was not observed".into()));
    }
    Ok(())
}
