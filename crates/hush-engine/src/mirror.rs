//! What Hush remembers about one window between calls: the last snapshot,
//! its refs and the view the agent last saw.

use std::collections::HashMap;
use std::fmt::Write;
use std::hash::Hash;

use hush_core::{Line, Node, OutlineOptions, Platform, Ref, RefTable, Role, Snapshot, View};

#[derive(Debug)]
pub(crate) struct Mirror<H> {
    refs: RefTable<H>,
    snapshot: Snapshot<H>,
    described_menus: Vec<String>,
    /// Snapshot index of each ref in the current view.
    index: HashMap<Ref, usize>,
    /// What the agent saw last; diffs are against this.
    pub(crate) seen: View,
    /// The view of the latest read (may be newer than `seen`).
    pub(crate) current: View,
}

impl<H: Clone + Eq + Hash> Mirror<H> {
    pub(crate) fn new(snapshot: Snapshot<H>, options: &OutlineOptions) -> Mirror<H> {
        let mut refs = RefTable::default();
        let (current, assigned) = View::build(&snapshot, &mut refs, options);
        Mirror {
            index: index_of(&assigned),
            refs,
            snapshot,
            described_menus: Vec::new(),
            seen: View::default(),
            current,
        }
    }

    /// Drawn labels have names but no native actions. Show the enabled
    /// commands alongside them on entry and when switching workspaces
    /// changes the menu bar. Other windows may have different menus.
    pub(crate) fn offer_commands(
        &mut self,
        platform: &impl Platform<Handle = H>,
        out: &mut String,
    ) {
        let snap = &self.snapshot;
        if !snap.window.main
            || snap.window.minimized
            || snap.menus.is_empty()
            || self.described_menus == snap.menus
            || !snap.nodes.iter().any(|n| n.role == Role::Seen)
        {
            return;
        }
        // Enumerating the menu tree is expensive. A failed read must not
        // turn every subsequent click into another catalogue request.
        self.described_menus.clone_from(&snap.menus);
        let Ok(entries) = platform.menus(&snap.app) else {
            return;
        };
        let offered = hush_core::menus::offered(&entries);
        // Keep whole menu lines. A clipped command can mean something else.
        let mut remaining = 1200;
        let mut first = true;
        for line in offered.lines() {
            // Standard menus crowd out document commands. File can
            // also contain the names of unrelated recent documents.
            if ["File:", "Edit:", "View:"]
                .iter()
                .any(|prefix| line.starts_with(prefix))
                || line.len() + 1 > remaining
            {
                continue;
            }
            if first {
                out.push_str("# Available commands (menu A > B)\n");
                first = false;
            }
            let _ = writeln!(out, "{line}");
            remaining -= line.len() + 1;
        }
    }

    /// Replaces the snapshot, keeping refs of elements that are still there.
    pub(crate) fn update(&mut self, snapshot: Snapshot<H>, options: &OutlineOptions) {
        let (current, assigned) = View::build(&snapshot, &mut self.refs, options);
        self.index = index_of(&assigned);
        self.snapshot = snapshot;
        self.current = current;
    }

    /// `r` and what's inside it, with names and values in full: the outline
    /// cuts them at `options.max_text`, and an agent focusing on one element
    /// is asking to read it.
    pub(crate) fn focused(&self, r: Ref, options: &OutlineOptions) -> Option<View> {
        let whole = OutlineOptions {
            max_text: FOCUS_TEXT,
            ..options.clone()
        };
        // On a copy, so the refs the agent has stay as they are.
        let (view, _) = View::build(&self.snapshot, &mut self.refs.clone(), &whole);
        view.subtree(r)
    }

    /// Keep readable text for a transient view before the next step
    /// replaces it. Compare compact lines as usual when computing diffs.
    pub(crate) fn reading(
        &self,
        lines: &[Line],
        options: &OutlineOptions,
        remaining: &mut usize,
    ) -> HashMap<Ref, String> {
        let mut expanded = HashMap::new();
        let mut clipped = lines
            .iter()
            .filter(|line| {
                (line.head.contains('…') || line.tail.contains('…'))
                    && self.node(line.r).is_some_and(|n| n.role == Role::Text)
            })
            .peekable();
        if clipped.peek().is_none() {
            return expanded;
        }
        let full = (*remaining > 0).then(|| self.readable_lines(options));
        for line in clipped {
            if let Some(long) = full.as_ref().and_then(|all| all.get(&line.r)) {
                if long.head == line.head && long.tail == line.tail {
                    continue;
                }
                let text = format!("{}{}\n", long.head, long.tail);
                if text.len() <= *remaining {
                    *remaining -= text.len();
                    expanded.insert(line.r, text);
                    continue;
                }
            }
            expanded.insert(
                line.r,
                format!("{}{} [reading limit]\n", line.head, line.tail),
            );
        }
        expanded
    }

    fn readable_lines(&self, options: &OutlineOptions) -> HashMap<Ref, Line> {
        let whole = OutlineOptions {
            max_text: FOCUS_TEXT,
            ..options.clone()
        };
        let (view, _) = View::build(&self.snapshot, &mut self.refs.clone(), &whole);
        view.lines.into_iter().map(|line| (line.r, line)).collect()
    }

    /// Lines that are new or changed since the agent's last look and that
    /// the outline cut short, written again in full: a message or document
    /// that a click just opened is what the agent reads next, and showing it
    /// here saves a call to focus on it. Empty when nothing was cut, and on a
    /// first look, where everything is new.
    pub(crate) fn new_text_in_full(&self, options: &OutlineOptions) -> String {
        if self.seen.lines.is_empty() {
            return String::new();
        }
        let before: HashMap<Ref, _> = self.seen.lines.iter().map(|l| (l.r, l)).collect();
        let cut: Vec<_> = self
            .current
            .lines
            .iter()
            .filter(|line| line.head.contains('…') || line.tail.contains('…'))
            .filter(|line| match before.get(&line.r) {
                None => true,
                // Text typed into a field came from the agent; echoing a
                // long document on every keystroke batch would cost more
                // than it tells.
                Some(old) => {
                    (old.head != line.head || old.tail != line.tail)
                        && !self
                            .node(line.r)
                            .is_some_and(|node| node.role.is_text_input())
                }
            })
            .collect();
        if cut.is_empty() {
            return String::new();
        }
        let full = self.readable_lines(options);
        let mut out = String::new();
        for line in cut {
            let Some(whole) = full.get(&line.r) else {
                continue;
            };
            if whole.head == line.head && whole.tail == line.tail {
                continue;
            }
            let text = format!("{} {}{}\n", whole.r, whole.head, whole.tail);
            if out.len() + text.len() > NEW_TEXT_BUDGET {
                let _ = writeln!(
                    out,
                    "# more was cut short: observe with focus on {} to read it",
                    line.r
                );
                break;
            }
            out.push_str(&text);
        }
        if out.is_empty() {
            out
        } else {
            format!("# in full:\n{out}")
        }
    }

    pub(crate) fn node(&self, r: Ref) -> Option<&Node<H>> {
        self.index.get(&r).map(|&i| &self.snapshot.nodes[i])
    }

    pub(crate) fn press_label(&self, r: Ref) -> Option<String> {
        let &i = self.index.get(&r)?;
        let node = &self.snapshot.nodes[i];
        Some(if node.role == Role::Row && node.name.trim().is_empty() {
            self.snapshot.row_label(i)
        } else {
            node.name.clone()
        })
    }

    /// Why `r` can't be acted on, when it's behind a sheet: a dialog attached
    /// to the window holds all of its input until it's answered, and a person
    /// can't reach anything else in the window. Accessibility can, so a step
    /// meant for after the dialog (set a field on the next note) changed the
    /// note the dialog was asking about.
    pub(crate) fn behind_sheet(&self, r: Ref) -> Option<String> {
        let nodes = &self.snapshot.nodes;
        let sheets: Vec<usize> = (0..nodes.len())
            .filter(|&i| nodes[i].role == hush_core::Role::Sheet)
            .collect();
        let target = *self.index.get(&r)?;
        let within = |mut i: usize, sheet: usize| loop {
            if i == sheet {
                return true;
            }
            match nodes[i].parent {
                Some(parent) => i = parent,
                None => return false,
            }
        };
        let sheet = *sheets.iter().find(|&&sheet| !within(target, sheet))?;
        if sheets.iter().any(|&other| within(target, other)) {
            return None;
        }
        let buttons: Vec<String> = (sheet + 1..nodes.len())
            .filter(|&i| {
                nodes[i].role == hush_core::Role::Button
                    && !nodes[i].name.is_empty()
                    && within(i, sheet)
            })
            .map(|i| {
                let r = self
                    .index
                    .iter()
                    .find(|(_, at)| **at == i)
                    .map(|(r, _)| format!("{r} "))
                    .unwrap_or_default();
                format!("{r}\"{}\"", nodes[i].name)
            })
            .collect();
        let choices = if buttons.is_empty() {
            String::new()
        } else {
            format!(" ({})", buttons.join(", "))
        };
        Some(format!(
            "{r} is behind a dialog in this window that waits for an answer{choices}; answer it first"
        ))
    }

    pub(crate) fn snapshot(&self) -> &Snapshot<H> {
        &self.snapshot
    }

    /// Refs of the current view with their nodes, in outline order.
    pub(crate) fn nodes(&self) -> impl Iterator<Item = (Ref, &Node<H>)> {
        self.current.lines.iter().filter_map(|line| {
            self.index
                .get(&line.r)
                .map(|&i| (line.r, &self.snapshot.nodes[i]))
        })
    }

    pub(crate) fn mark_seen(&mut self) {
        self.seen = self.current.clone();
    }
}

/// Characters of a name or value shown when focusing: a long message or
/// document paragraph, short of a whole document.
const FOCUS_TEXT: usize = 4000;

/// Characters of new text written in full after a change: two or three
/// messages or a page of a document, about 2,000 tokens.
pub(crate) const NEW_TEXT_BUDGET: usize = 8000;

fn index_of(assigned: &[Option<Ref>]) -> HashMap<Ref, usize> {
    assigned
        .iter()
        .enumerate()
        .filter_map(|(i, r)| r.map(|r| (r, i)))
        .collect()
}
