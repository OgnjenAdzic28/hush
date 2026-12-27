//! Which nodes of a snapshot get a line, at what depth and under which name.

use super::OutlineOptions;
use crate::model::{Node, Rect, Role, Snapshot, States};

/// Which nodes get a line, at what depth and under which name.
pub(super) struct Plan {
    pub(super) include: Vec<bool>,
    pub(super) depth: Vec<u16>,
    /// Names made up for unnamed rows from the text inside them.
    pub(super) names: Vec<Option<String>>,
    pub(super) hidden_rows: Vec<usize>,
    pub(super) offscreen: Vec<usize>,
    /// Text already folded into a row's name.
    consumed: Vec<bool>,
}

impl Plan {
    fn name_of<'s, H>(&'s self, index: usize, snapshot: &'s Snapshot<H>) -> &'s str {
        self.names[index]
            .as_deref()
            .unwrap_or(snapshot.nodes[index].name.trim())
    }

    pub(super) fn new<H>(snapshot: &Snapshot<H>, options: &OutlineOptions) -> Plan {
        let count = snapshot.nodes.len();
        let mut plan = Plan {
            include: vec![false; count],
            depth: vec![0; count],
            names: vec![None; count],
            hidden_rows: vec![0; count],
            offscreen: vec![0; count],
            consumed: vec![false; count],
        };
        if count == 0 {
            return plan;
        }
        let bounds = Rect {
            x: 0.0,
            y: 0.0,
            w: snapshot.window.frame.w,
            h: snapshot.window.frame.h,
        };
        let mut walk = Walk {
            snapshot,
            options,
            plan: &mut plan,
        };
        walk.visit(
            0,
            Context {
                bounds,
                anchor: None,
                depth: 0,
                parent_name: "",
                parent_is_window: false,
                in_control: false,
            },
        );
        plan.merge_text_runs(snapshot);
        plan
    }

    /// Consecutive text lines under the same line read as one: a
    /// paragraph, a chat message, a grid of letters. A run keeps the ref of
    /// its first text.
    fn merge_text_runs<H>(&mut self, snapshot: &Snapshot<H>) {
        let mut previous: Option<usize> = None;
        for index in 0..snapshot.nodes.len() {
            if !self.include[index] {
                continue;
            }
            let is_text = snapshot.nodes[index].role == Role::Text;
            if let Some(head) = previous
                && is_text
                && snapshot.nodes[head].role == Role::Text
                && self.depth[head] == self.depth[index]
                && self.line_parent(snapshot, head) == self.line_parent(snapshot, index)
            {
                let joined = format!(
                    "{} {}",
                    self.name_of(head, snapshot),
                    snapshot.nodes[index].name.trim()
                );
                self.names[head] = Some(joined);
                self.include[index] = false;
                continue;
            }
            previous = Some(index);
        }
    }

    fn line_parent<H>(&self, snapshot: &Snapshot<H>, index: usize) -> Option<usize> {
        let mut current = snapshot.nodes[index].parent;
        while let Some(parent) = current {
            if self.include[parent] {
                return Some(parent);
            }
            current = snapshot.nodes[parent].parent;
        }
        None
    }
}

struct Walk<'a, H> {
    snapshot: &'a Snapshot<H>,
    options: &'a OutlineOptions,
    plan: &'a mut Plan,
}

/// What a node inherits from the lines above it.
#[derive(Clone, Copy)]
struct Context<'n> {
    bounds: Rect,
    /// The nearest included ancestor, which elision counts attach to.
    anchor: Option<usize>,
    depth: u16,
    /// The name a child would repeat if it were a duplicate.
    parent_name: &'n str,
    /// The name above is a window's title, which names the document, not
    /// the text inside it: a page titled "Pricing - Acme" still shows its
    /// "Pricing" heading.
    parent_is_window: bool,
    /// Inside a button, link or other control, whose name already says
    /// what its icons and labels show.
    in_control: bool,
}

impl<H> Walk<'_, H> {
    fn visit(&mut self, index: usize, context: Context<'_>) {
        let anchor = context.anchor;
        let node = &self.snapshot.nodes[index];
        let is_root = index == 0;
        if self.plan.consumed[index] || (!is_root && node.states.has(States::HIDDEN)) {
            return;
        }
        let outside = node.states.has(States::OFFSCREEN)
            || node
                .frame
                .is_some_and(|f| !f.is_empty() && !f.intersects(&context.bounds));
        if !is_root && outside {
            if let Some(anchor) = anchor {
                self.plan.offscreen[anchor] += 1;
            }
            return;
        }
        // A zero-size control can't be seen or clicked; a zero-size wrapper
        // may still hold visible children, so it is walked through.
        let empty = node.frame.is_some_and(|f| f.is_empty());
        let scrolled = node.states.has(States::SCROLLED);
        if !is_root && empty && !scrolled && !node.role.is_transparent() && node.role != Role::Row {
            return;
        }

        let mut name = node.name.trim().to_owned();
        if node.role == Role::Row && name.is_empty() {
            name = self.row_label(index);
        }
        let include = is_root || worth_a_line(node, &name, &context);
        if include {
            self.plan.include[index] = true;
            self.plan.depth[index] = context.depth;
            if name != node.name {
                self.plan.names[index] = Some(name.clone());
            }
        }

        if node.unread > 0 {
            let owner = if include { Some(index) } else { anchor };
            self.plan.hidden_rows[owner.unwrap_or(index)] += node.unread;
        }

        let bounds = match (node.role, node.frame) {
            (Role::Sheet, Some(rect)) if !rect.is_empty() => rect,
            _ => context.bounds,
        };
        let inner = if include {
            Context {
                bounds,
                anchor: Some(index),
                depth: context.depth + 1,
                parent_name: &name,
                parent_is_window: matches!(node.role, Role::Window | Role::Dialog | Role::Sheet),
                in_control: context.in_control || node.role.is_control(),
            }
        } else {
            Context {
                in_control: context.in_control || node.role.is_control(),
                bounds,
                ..context
            }
        };
        let is_rows_container = matches!(node.role, Role::List | Role::Table | Role::Outline);
        let mut rows = 0;
        let mut previous_label = String::new();
        for &child in self.snapshot.children(index) {
            let child_node = &self.snapshot.nodes[child];
            if is_rows_container && child_node.role == Role::Row {
                rows += 1;
                if rows > self.options.max_rows {
                    self.plan.hidden_rows[inner.anchor.unwrap_or(index)] += 1;
                    continue;
                }
            }
            // An icon and its caption often carry the same words.
            if matches!(child_node.role, Role::Text | Role::Image) {
                let label = child_node.name.trim();
                if !label.is_empty() && label == previous_label {
                    continue;
                }
                previous_label = label.to_owned();
            }
            self.visit(child, inner);
        }
    }

    /// An unnamed row reads as the first three texts inside it, so
    /// `row "Invoice.pdf · 2 MB"` replaces a row plus its text lines.
    fn row_label(&mut self, row: usize) -> String {
        self.snapshot
            .row_text(row, &mut |i| self.plan.consumed[i] = true)
            .parts
            .join(" · ")
    }
}

#[derive(Default)]
struct RowText<'a> {
    parts: Vec<&'a str>,
    uncertain: bool,
}

impl<H> Snapshot<H> {
    /// The label used in a confirmation prompt for a row without a native name.
    pub fn row_label(&self, index: usize) -> String {
        self.row_text(index, &mut |_| {}).parts.join(" · ")
    }

    /// Find one row across the entire snapshot, before folding or clipping.
    /// A summary with several labels isn't an exact name for a selection.
    pub fn named_row(&self, name: &str) -> Option<&Node<H>> {
        if name.trim().is_empty() {
            return None;
        }
        let mut found = None;
        for (index, row) in self
            .nodes
            .iter()
            .enumerate()
            .filter(|(_, n)| n.role == Role::Row)
        {
            if row.name.trim().is_empty() {
                let text = self.row_text(index, &mut |_| {});
                match text.parts.as_slice() {
                    [part] if *part == name.trim() => {
                        if text.uncertain || *part != name {
                            return None;
                        }
                    }
                    [_, _, ..] if text.parts.join(" · ") == name.trim() => return None,
                    _ => continue,
                }
            } else if row.name.trim() != name.trim() {
                continue;
            } else if row.name != name {
                return None;
            }
            if found.replace(row).is_some() {
                return None;
            }
        }
        found
    }

    fn row_text(&self, row: usize, consumed: &mut impl FnMut(usize)) -> RowText<'_> {
        let mut text = RowText::default();
        self.collect_text(row, &mut text, consumed);
        text
    }

    fn collect_text<'a>(
        &'a self,
        index: usize,
        text: &mut RowText<'a>,
        consumed: &mut impl FnMut(usize),
    ) {
        let parent = &self.nodes[index];
        text.uncertain |= parent.unread > 0 || unavailable(parent);
        for &child in self.children(index) {
            let node = &self.nodes[child];
            match node.role {
                Role::Text | Role::Heading => {
                    let part = node.name.trim();
                    text.uncertain |= unavailable(node) || part != node.name || node.unread > 0;
                    if !part.is_empty() && text.parts.len() < 3 && !text.parts.contains(&part) {
                        text.parts.push(part);
                    }
                    consumed(child);
                }
                Role::Cell | Role::Group | Role::Other => self.collect_text(child, text, consumed),
                _ => {}
            }
        }
    }
}

fn unavailable<H>(node: &Node<H>) -> bool {
    [
        States::DISABLED,
        States::HIDDEN,
        States::OFFSCREEN,
        States::BUSY,
    ]
    .iter()
    .any(|&flag| node.states.has(flag))
}

fn worth_a_line<H>(node: &Node<H>, name: &str, context: &Context<'_>) -> bool {
    let repeats_parent = name == context.parent_name;
    match node.role {
        // Web apps often label a group with all the text inside it (a chat
        // message, a card); the text lines would say it all again.
        Role::Text | Role::Heading | Role::Image => {
            // Short text ("3", "OK") appears inside unrelated labels by
            // chance, so only longer text is matched as part of one.
            let repeated = repeats_parent
                || (!context.parent_is_window
                    && name.chars().count() >= 4
                    && context.parent_name.contains(name));
            !context.in_control && !name.is_empty() && !repeated
        }
        role if role.is_transparent() => !context.in_control && !name.is_empty() && !repeats_parent,
        role if role.is_control() && context.in_control => !repeats_parent,
        _ => true,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{node, snapshot};

    #[test]
    fn a_row_summary_or_a_hidden_duplicate_is_not_an_exact_selection() {
        let mut nodes = vec![
            node(1, Role::Window, "Doc", None),
            node(2, Role::Row, "", Some(0)),
            node(3, Role::Cell, "", Some(1)),
            node(4, Role::Heading, "Inbox", Some(2)),
        ];
        let ui = snapshot(nodes.clone());
        assert_eq!(ui.row_label(1), "Inbox");
        assert_eq!(ui.named_row("Inbox").unwrap().handle, 2);
        assert!(ui.named_row("inbox").is_none());
        assert!(ui.named_row(" Inbox").is_none());
        nodes[2].unread = 1;
        assert!(snapshot(nodes.clone()).named_row("Inbox").is_none());
        nodes[2].unread = 0;
        nodes[3].states = States::HIDDEN;
        assert!(snapshot(nodes.clone()).named_row("Inbox").is_none());
        nodes[3].states = States::default();
        let mut duplicate = node(5, Role::Row, "Inbox", Some(0));
        duplicate.states = States::DISABLED;
        nodes.push(duplicate);
        assert!(snapshot(nodes.clone()).named_row("Inbox").is_none());
        nodes.pop();
        nodes.push(node(6, Role::Text, "3", Some(2)));
        let ui = snapshot(nodes);
        assert_eq!(ui.row_label(1), "Inbox · 3");
        assert!(ui.named_row("Inbox · 3").is_none());
        assert!(ui.named_row("Inbox").is_none());
    }
}
