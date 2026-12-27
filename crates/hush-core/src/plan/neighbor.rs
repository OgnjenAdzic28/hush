//! A layout relation must be true on both sides of an edit. Never choose
//! between candidate fields by rank, tree order or a guessed ref.

use crate::{Actions, Node, Rect, Role, States};

fn bounds<H>(node: &Node<H>) -> Option<Rect> {
    let r = node.frame?;
    (!r.is_empty()
        && [r.x, r.y, r.w, r.h].into_iter().all(f64::is_finite)
        && !node.states.has(States::SCROLLED))
    .then_some(r)
}

/// The only unnamed text input immediately to the right of an exact label.
/// Require complete, same-parent geometry and an unobstructed row.
pub fn field_right_of<'a, H>(label: &Node<H>, nodes: &'a [Node<H>]) -> Option<&'a Node<H>> {
    let parent = nodes.get(label.parent?)?;
    if parent.unread != 0 {
        return None;
    }
    let left = bounds(label)?;
    let edge = left.x + left.w;
    let siblings = || {
        nodes
            .iter()
            .filter(|n| n.parent == label.parent && !std::ptr::eq(*n, label))
    };
    let mut fields = siblings().filter(|n| {
        let Some(r) = bounds(n) else { return false };
        let row_height = left.h.min(r.h);
        n.role == Role::TextField
            && n.name.is_empty()
            && n.actions.has(Actions::SET_VALUE)
            && (0.0..=row_height).contains(&(r.x - edge))
            && (left.center().1 - r.center().1).abs() <= row_height / 4.0
    });
    let (Some(field), None) = (fields.next(), fields.next()) else {
        return None;
    };
    let r = bounds(field)?;
    let row = Rect {
        x: edge,
        w: r.x + r.w - edge,
        ..r
    };
    for sibling in siblings().filter(|n| !std::ptr::eq(*n, field)) {
        if let Some(frame) = bounds(sibling) {
            if frame.intersects(&row) || frame.intersects(&left) {
                return None;
            }
        } else if matches!(
            sibling.role,
            Role::TextField | Role::SecureField | Role::SearchField
        ) {
            return None;
        }
    }
    Some(field)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn node(role: Role, x: f64, y: f64) -> Node<()> {
        Node {
            handle: (),
            role,
            name: String::new(),
            value: None,
            frame: Some(Rect {
                x,
                y,
                w: 80.0,
                h: 20.0,
            }),
            states: States::default(),
            actions: Actions::SET_VALUE,
            parent: Some(0),
            unread: 0,
        }
    }

    #[test]
    fn pairs_by_row_not_by_order() {
        let mut nodes = vec![
            node(Role::Dialog, 0., 0.),
            node(Role::TextField, 98., 42.),
            node(Role::Button, 10., 12.),
            node(Role::TextField, 98., 12.),
        ];
        nodes[0].parent = None;
        let found = field_right_of(&nodes[2], &nodes).unwrap();
        assert!(std::ptr::eq(found, &nodes[3]));
        nodes[3].name = "Different".into();
        assert!(field_right_of(&nodes[2], &nodes).is_none());
        nodes[3].name.clear();
        nodes[3].parent = Some(1);
        assert!(field_right_of(&nodes[2], &nodes).is_none());
    }

    #[test]
    fn refuses_ambiguous_incomplete_or_obstructed_layouts() {
        let mut nodes = vec![
            node(Role::Dialog, 0., 0.),
            node(Role::Text, 10., 12.),
            node(Role::TextField, 98., 12.),
        ];
        nodes[0].parent = None;
        for extra in [
            node(Role::TextField, 98., 12.),
            node(Role::SecureField, 91., 12.),
            node(Role::Button, 170., 14.),
        ] {
            nodes.push(extra);
            assert!(field_right_of(&nodes[1], &nodes).is_none());
            nodes.pop();
        }
        nodes[0].unread = 1;
        assert!(field_right_of(&nodes[1], &nodes).is_none());
        nodes[0].unread = 0;
        nodes[2].states.set(States::SCROLLED, true);
        assert!(field_right_of(&nodes[1], &nodes).is_none());
        nodes[2].frame = None;
        assert!(field_right_of(&nodes[1], &nodes).is_none());
    }
}
