//! What Hush remembers about one window between calls: the last snapshot,
//! its refs and the view the agent last saw.

use std::collections::HashMap;
use std::fmt::Write;
use std::hash::Hash;

use hush_core::{Node, OutlineOptions, Ref, RefTable, Snapshot, View};

#[derive(Debug)]
pub(crate) struct Mirror<H> {
    refs: RefTable<H>,
    snapshot: Snapshot<H>,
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
            seen: View::default(),
            current,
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
        let whole = OutlineOptions {
            max_text: FOCUS_TEXT,
            ..options.clone()
        };
        let (view, _) = View::build(&self.snapshot, &mut self.refs.clone(), &whole);
        let full: HashMap<Ref, _> = view.lines.iter().map(|l| (l.r, l)).collect();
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
const NEW_TEXT_BUDGET: usize = 8000;

fn index_of(assigned: &[Option<Ref>]) -> HashMap<Ref, usize> {
    assigned
        .iter()
        .enumerate()
        .filter_map(|(i, r)| r.map(|r| (r, i)))
        .collect()
}
