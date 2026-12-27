//! Resolve each step against the read that proved the previous one. A failed
//! read after dispatch is uncertain, so the caller must never replay the batch.

use super::{
    CONDITION_POLL, Mirror, OUTLINE_BUDGET, key,
    native::{available, exact},
};
use crate::Engine;
use hush_core::plan::{self, Action, Address, Goal};
use hush_core::{
    Access, AppInfo, Button, Error, Platform, Result, States, Step, Target, WindowInfo,
};
use std::collections::hash_map::Entry;
use std::time::Instant;

enum Read {
    Initial,
    AfterAction,
    AfterSelection,
}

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
        let (pid, id) = key(&app, &window);
        // Voice returns to this session between steps so a correction can cancel
        // the rest. A new document with the same title needs a new observation.
        if let Some(&prior) = self.worked_in.get(&pid)
            && prior != id
            && self
                .mirrors
                .get(&(pid, prior))
                .is_some_and(|m| m.snapshot().window.title == title)
        {
            return Err(Error::Stale(
                "another window took that title, observe again".into(),
            ));
        }
        self.claim(&app, &window)?;
        let mut skipped = 0;
        self.plan_read(&app, &mut window, Read::Initial)?;
        let views_only = actions.iter().all(|a| matches!(a.goal, Goal::Selected));
        self.worked_in.insert(pid, id);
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
                        crate::confirm::check(&self.limits, &app, step, mirror, false, &steps[i])
                            .map_err(|_| Error::Permission(format!(
                                "the user wants to be asked before pressing \"{}\" in {}. After approval, use act with confirm for that press only",
                                action.target.label().name, app.name
                            )))?;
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
                let selected = views_only.then(|| {
                    let r = super::target_ref(&step).expect("selection has a native target");
                    (
                        window.title.clone(),
                        self.mirror(&app, &window)
                            .node(r)
                            .expect("resolved above")
                            .handle
                            .clone(),
                    )
                });
                self.run(&app, &window, &step, &mut false, true)
                    .and_then(|_| {
                        // An explicitly predicted title change must still belong to
                        // the same OS window. Never resolve the next step by title.
                        if let Goal::Window(title) = &action.goal {
                            window.title.clone_from(title);
                        }
                        let read = if views_only {
                            Read::AfterSelection
                        } else {
                            Read::AfterAction
                        };
                        self.plan_read(&app, &mut window, read)?;
                        if let Some((before, handle)) = &selected
                            && *before != window.title
                            && locate(action, self.mirror(&app, &window))?.1.handle != *handle
                        {
                            return Err(Error::Stale(
                                "view selector changed with the title".into(),
                            ));
                        }
                        Ok(())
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

    fn plan_read(&mut self, app: &AppInfo, window: &mut WindowInfo, phase: Read) -> Result<()> {
        let deadline = Instant::now() + crate::wait::STEP_LIMIT;
        let snapshot = loop {
            let snapshot = self.read_mode(app, window, true)?;
            if snapshot.app.pid != app.pid || snapshot.window.id != window.id {
                return Err(Error::Stale("plan window changed".into()));
            }
            let windows = self.platform.windows(app)?;
            let actual = windows
                .iter()
                .find(|w| w.id == window.id && !w.minimized)
                .ok_or_else(|| Error::Stale("plan window closed or minimized".into()))?;
            if windows.iter().any(|w| {
                w.id != window.id && (w.main || w.title == window.title || w.title == actual.title)
            }) {
                return Err(Error::Stale("plan window replaced or ambiguous".into()));
            }
            if actual.title == window.title && snapshot.window.title == window.title {
                break snapshot;
            }
            // A view switch may briefly put progress in the title. Poll at the
            // existing condition cadence, with no new input and no retargeting.
            if matches!(phase, Read::Initial) || Instant::now() >= deadline {
                return Err(Error::Stale("plan window title changed".into()));
            }
            if matches!(phase, Read::AfterSelection) {
                // A view selector can itself rename the window. Accept the
                // title only on a fresh read and only for a selection-only plan.
                window.clone_from(actual);
            }
            std::thread::sleep(
                CONDITION_POLL.min(deadline.saturating_duration_since(Instant::now())),
            );
        };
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

fn locate<'a, H: Clone + Eq + std::hash::Hash>(
    action: &Action,
    mirror: &'a Mirror<H>,
) -> Result<(hush_core::Ref, &'a hush_core::Node<H>)> {
    let label = action.target.label();
    if label.role == hush_core::Role::Row && matches!(action.goal, Goal::Selected) {
        let row = mirror
            .snapshot()
            .named_row(&label.name)
            .ok_or_else(|| Error::NotFound("Expected one available native row".into()))?;
        return available(mirror, row);
    }
    let (r, node) = exact(mirror, label.role, &label.name)?;
    if let Address::FieldRightOf(_) = action.target {
        let field = plan::field_right_of(node, &mirror.snapshot().nodes).ok_or_else(|| {
            Error::NotFound("expected one unnamed field immediately right of the label".into())
        })?;
        return available(mirror, field);
    }
    Ok((r, node))
}

fn resolve<H: Clone + Eq + std::hash::Hash>(
    action: &Action,
    mirror: &Mirror<H>,
) -> Result<Option<Step>> {
    let (r, node) = locate(action, mirror)?;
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
    if action.target.label().role == hush_core::Role::Row {
        // A press can open the item. Ask for selection even on pressable rows.
        return Ok(Some(Step::Select { r }));
    }
    Ok(Some(Step::Click {
        target: Target::Ref(r),
        button: Button::Left,
        count: 1,
    }))
}

fn verify<H: Clone + Eq + std::hash::Hash>(action: &Action, mirror: &Mirror<H>) -> Result<()> {
    let (_, node) = match &action.goal {
        Goal::Window(title) if *title == mirror.snapshot().window.title => return Ok(()),
        Goal::Appears(proof, _) => exact(mirror, proof.role, &proof.name)?,
        _ => locate(action, mirror)?,
    };
    if !action.satisfied(node) {
        return Err(Error::Stale("expected state was not observed".into()));
    }
    Ok(())
}
