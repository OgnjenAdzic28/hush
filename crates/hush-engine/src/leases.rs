//! Which agent is acting on which window, when several share one host.
//!
//! Two agents acting on the same window undo each other: one types into a
//! field the other just cleared, one's diff reports the other's clicks. So a
//! window belongs to the session that last acted on it until that session
//! has gone `HOLD` without a step there, or ends. Another session's act is
//! refused with who has it and how to go on. Reading (observe, see) stays
//! open to everyone.

use std::collections::HashMap;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, PoisonError};
use std::time::{Duration, Instant};

use hush_core::{Error, Result};

/// How long a window stays with a session after its last step there. Long
/// enough to cover an agent's model turn between two acts (a few seconds,
/// up to about 15 s for a slow model), short enough that a window an agent
/// walked away from frees up soon.
pub const HOLD: Duration = Duration::from_secs(20);

/// The windows held across one host's sessions.
#[derive(Debug, Default)]
pub struct Leases {
    held: Mutex<HashMap<(u32, u64), Hold>>,
    next: AtomicU64,
}

#[derive(Debug)]
struct Hold {
    by: u64,
    name: String,
    last: Instant,
}

impl Leases {
    /// A holder for one session. Its windows free up when it's dropped.
    pub fn holder(self: &Arc<Self>, name: &str) -> Lease {
        Lease {
            leases: Arc::clone(self),
            id: self.next.fetch_add(1, Ordering::Relaxed),
            name: name.to_owned(),
        }
    }

    fn held(&self) -> std::sync::MutexGuard<'_, HashMap<(u32, u64), Hold>> {
        self.held.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

/// One session's claim on the windows it acts on.
#[derive(Debug)]
pub struct Lease {
    leases: Arc<Leases>,
    id: u64,
    name: String,
}

impl Lease {
    /// What other sessions are told holds the window: the agent's name.
    pub fn rename(&mut self, name: &str) {
        self.name = name.to_owned();
    }

    /// Takes the window for this session, or says who has it.
    pub(crate) fn claim(&self, window: (u32, u64), app: &str, now: Instant) -> Result<()> {
        let mut held = self.leases.held();
        if let Some(hold) = held.get(&window)
            && hold.by != self.id
            && now.saturating_duration_since(hold.last) < HOLD
        {
            let ago = now.saturating_duration_since(hold.last).as_secs();
            return Err(Error::Unsupported(format!(
                "{} is acting on this {app} window (last step {ago} s ago). Open another window \
                 of the app (menu File > New Window) and act there, or wait: it frees {} s after \
                 their last step",
                hold.name,
                HOLD.as_secs()
            )));
        }
        held.insert(
            window,
            Hold {
                by: self.id,
                name: self.name.clone(),
                last: now,
            },
        );
        Ok(())
    }
}

impl Drop for Lease {
    fn drop(&mut self) {
        self.leases.held().retain(|_, hold| hold.by != self.id);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_window_is_one_sessions_until_it_goes_quiet_or_ends() {
        let leases = Arc::new(Leases::default());
        let codex = leases.holder("Codex");
        let claude = leases.holder("Claude Code");
        let start = Instant::now();
        let notes = (42, 7);
        codex.claim(notes, "Notes", start).unwrap();
        codex.claim(notes, "Notes", start).unwrap();
        let refused = claude
            .claim(notes, "Notes", start + Duration::from_secs(4))
            .unwrap_err()
            .to_string();
        assert!(
            refused.contains("Codex is acting on this Notes window (last step 4 s ago)"),
            "{refused}"
        );
        claude.claim((42, 8), "Notes", start).unwrap();
        claude.claim(notes, "Notes", start + HOLD).unwrap();
        assert!(
            codex.claim(notes, "Notes", start + HOLD).is_err(),
            "now it's Claude's"
        );
        drop(claude);
        codex.claim(notes, "Notes", start + HOLD).unwrap();
    }
}
