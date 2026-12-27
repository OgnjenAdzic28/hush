//! Reading one window's AT-SPI tree into a snapshot.
//!
//! As on macOS, speed comes from reading less: nothing that isn't showing is
//! descended into, chrome like scroll bars is skipped, and a hard budget
//! keeps one huge window from stalling a call. On top of that the tree is
//! read a level at a time, with every call for the level sent at once, so a
//! window costs about two round trips per level of depth rather than five
//! per element.

use futures_util::future::{OptionFuture, join_all};
use hush_core::{AppInfo, Node, Role, Snapshot, States, WindowInfo};

use crate::bus::{Bus, Coords, Element, Reply};
use crate::roles::{self, Mapped, state};

/// Elements read per window before the rest is only counted.
const BUDGET: usize = 2500;

/// A node read so far, with its children's places in the read order.
struct Read {
    node: Node<Element>,
    children: Vec<usize>,
}

pub(crate) async fn window(
    bus: &Bus,
    app: &AppInfo,
    info: &WindowInfo,
    root: &Element,
) -> Reply<Snapshot<Element>> {
    let snapshot = read(bus, app, info, root, Shown::Showing).await?;
    // GTK 4 before 4.10 marks only the window itself showing, and the rest
    // merely visible: the whole window would read as hidden.
    let nothing_shown = snapshot.nodes.len() > 1
        && snapshot.nodes[1..]
            .iter()
            .all(|node| node.states.has(States::OFFSCREEN));
    if nothing_shown {
        return read(bus, app, info, root, Shown::Visible).await;
    }
    Ok(snapshot)
}

/// Which state says an element is on screen.
#[derive(Clone, Copy)]
enum Shown {
    Showing,
    /// For toolkits that never report showing.
    Visible,
}

async fn read(
    bus: &Bus,
    app: &AppInfo,
    info: &WindowInfo,
    root: &Element,
    shown: Shown,
) -> Reply<Snapshot<Element>> {
    let mut info = info.clone();
    if let Ok(Some(frame)) = bus.frame(root, Coords::Screen).await {
        info.frame = frame;
    }
    let mut read: Vec<Read> = Vec::new();
    let mut level: Vec<(Element, Option<usize>)> = vec![(root.clone(), None)];
    while !level.is_empty() {
        let results = join_all(
            level
                .iter()
                .map(|(element, parent)| read_one(bus, element, parent.is_none(), shown)),
        )
        .await;
        let mut next = Vec::new();
        let mut tabs = Vec::new();
        for ((_, parent), result) in level.into_iter().zip(results) {
            let (node, children) = match result {
                Ok(Some(found)) => found,
                Ok(None) => continue,
                // A child that went away between listing and reading.
                Err(_) if parent.is_some() => continue,
                Err(e) => return Err(e),
            };
            let place = read.len();
            if node.role == Role::TabGroup {
                tabs.push(place);
            }
            read.push(Read {
                node: Node { parent, ..node },
                children: Vec::new(),
            });
            if let Some(parent) = parent {
                read[parent].children.push(place);
            }
            next.extend(children.into_iter().map(|child| (child, Some(place))));
        }
        let room = BUDGET.saturating_sub(read.len());
        limit(&mut next, room, &tabs, |parent| {
            read[parent].node.unread += 1
        });
        level = next;
    }
    Ok(Snapshot::new(
        app.clone(),
        info,
        pre_order(read),
        Vec::new(),
    ))
}

/// The nodes read level by level, put parents first as `Snapshot` needs,
/// with each `parent` pointing at its new place.
fn pre_order(mut read: Vec<Read>) -> Vec<Node<Element>> {
    let mut nodes = Vec::with_capacity(read.len());
    if read.is_empty() {
        return nodes;
    }
    let mut stack: Vec<(usize, Option<usize>)> = vec![(0, None)];
    while let Some((place, parent)) = stack.pop() {
        let index = nodes.len();
        let children = std::mem::take(&mut read[place].children);
        let mut node = read[place].node.clone();
        node.parent = parent;
        nodes.push(node);
        stack.extend(children.into_iter().rev().map(|child| (child, Some(index))));
    }
    nodes
}

/// One element and its children (none when it isn't showing). `None` for
/// chrome that is never worth reading.
async fn read_one(
    bus: &Bus,
    element: &Element,
    root: bool,
    shown: Shown,
) -> Reply<Option<(Node<Element>, Vec<Element>)>> {
    let (set, role_name, name, frame) = futures_util::join!(
        bus.states(element),
        bus.role(element),
        bus.name(element),
        bus.frame(element, Coords::Window),
    );
    let set = set?;
    let atspi_role = role_name?;
    let role = match roles::map(atspi_role, set) {
        Mapped::Role(role) => role,
        Mapped::Skip if !root => return Ok(None),
        Mapped::Skip => Role::Window,
    };
    let name = name.unwrap_or_default();
    let showing = root
        || set.has(match shown {
            Shown::Showing => state::SHOWING,
            Shown::Visible => state::VISIBLE,
        });
    // The second round: whatever the first round says is worth asking for.
    let (text, number, description, children) = futures_util::join!(
        OptionFuture::from(
            roles::has_text_value(role, set).then(|| text_value(bus, element, role))
        ),
        OptionFuture::from(roles::has_number_value(role).then(|| bus.number(element))),
        OptionFuture::from(name.trim().is_empty().then(|| bus.description(element))),
        OptionFuture::from(showing.then(|| bus.children(element))),
    );
    let value = match (text, number) {
        (Some(text), _) => text,
        (_, Some(n)) => n.ok().map(format_number),
        _ => None,
    };
    let name = match description {
        Some(description) => description.unwrap_or_default(),
        None => name,
    };
    let mut states = roles::states(role, atspi_role, set);
    states.set(States::OFFSCREEN, !showing);
    let node = Node {
        handle: element.clone(),
        role,
        name: name.trim().to_owned(),
        value,
        frame: frame.ok().flatten(),
        states,
        actions: roles::actions(role),
        parent: None,
        unread: 0,
    };
    Ok(Some((
        node,
        children.and_then(Result::ok).unwrap_or_default(),
    )))
}

/// Whole numbers without a decimal point, so a slider at 50 reads "50".
fn format_number(n: f64) -> String {
    if n.fract() == 0.0 && n.abs() < 1e15 {
        format!("{}", n as i64)
    } else {
        format!("{n}")
    }
}

/// GTK 4.14's editable text adapter clamps the usual end offset of -1
/// to zero. Only retry an empty read, and never expand a password range.
async fn text_value(bus: &Bus, element: &Element, role: Role) -> Option<String> {
    let text = bus.text(element, -1).await.ok()?;
    if !text.is_empty() || role == Role::SecureField {
        return Some(text);
    }
    let Ok(count @ 1..) = bus.character_count(element).await else {
        return Some(text);
    };
    let text = bus.text(element, count).await.ok()?;
    // A concurrent edit may leave a valid-looking prefix. Do not treat
    // that prefix as the whole value in a checked plan.
    (text.chars().count() == usize::try_from(count).ok()?
        && bus.character_count(element).await.ok()? == count)
        .then_some(text)
}

/// Split scarce slots round-robin between parents, reserving up to half
/// for tab bars so a grid doesn't hide the way out. Preserve source order.
fn limit<T>(
    level: &mut Vec<(T, Option<usize>)>,
    room: usize,
    tabs: &[usize],
    mut skipped: impl FnMut(usize),
) {
    if level.len() <= room {
        return;
    }
    let mut groups = std::collections::VecDeque::new();
    let mut navigation = std::collections::VecDeque::new();
    let mut start = 0;
    for group in level.chunk_by(|a, b| a.1 == b.1) {
        let range = start..start + group.len();
        if group[0].1.is_some_and(|p| tabs.binary_search(&p).is_ok()) {
            navigation.push_back(range);
        } else {
            groups.push_back(range);
        }
        start += group.len();
    }
    let mut keep = vec![false; level.len()];
    for slot in 0..room {
        let queue = if groups.is_empty() || (slot < room / 2 && !navigation.is_empty()) {
            &mut navigation
        } else {
            &mut groups
        };
        let Some(mut group) = queue.pop_front() else {
            break;
        };
        keep[group.start] = true;
        group.start += 1;
        if !group.is_empty() {
            queue.push_back(group);
        }
    }
    let mut positions = keep.into_iter();
    level.retain(|(_, parent)| {
        let take = positions.next().expect("one flag per child");
        if !take && let Some(parent) = *parent {
            skipped(parent);
        }
        take
    });
}

#[cfg(test)]
mod tests {
    use super::limit;

    #[test]
    fn a_grid_cannot_consume_the_entire_budget_before_a_sibling_tab_bar() {
        let mut nodes: Vec<_> = (0..1000).map(|i| (i, Some(0))).collect();
        nodes.extend([(1000, Some(1)), (1001, Some(1)), (1002, Some(2))]);
        let mut missed = [0; 3];
        limit(&mut nodes, 6, &[], |parent| missed[parent] += 1);
        assert_eq!(missed, [997, 0, 0]);
        assert_eq!(
            nodes.iter().map(|x| x.0).collect::<Vec<_>>(),
            [0, 1, 2, 1000, 1001, 1002]
        );
    }

    #[test]
    fn many_siblings_cannot_hide_the_selected_tab_at_the_end_of_a_short_bar() {
        let mut nodes: Vec<_> = (0..1000).map(|i| (i, Some(0))).collect();
        nodes.extend([(1000, Some(1)), (1001, Some(1))]);
        nodes.extend((1002..2002).map(|i| (i, Some(2))));
        nodes.extend((2002..2102).map(|i| (i, Some(i - 1999))));
        let mut missed = [0; 103];
        limit(&mut nodes, 4, &[1], |parent| missed[parent] += 1);
        assert_eq!(
            nodes.iter().map(|x| x.0).collect::<Vec<_>>(),
            [0, 1000, 1001, 1002]
        );
        assert_eq!(missed[..3], [999, 0, 999]);
        assert_eq!(missed[3..], [1; 100]);
    }

    #[test]
    fn a_large_tab_bar_leaves_room_for_other_controls() {
        let mut nodes: Vec<_> = (0..1000).map(|i| (i, Some(0))).collect();
        nodes.extend([(1000, Some(1)), (1001, Some(2))]);
        let mut missed = [0; 3];
        limit(&mut nodes, 5, &[0], |parent| missed[parent] += 1);
        assert_eq!(missed, [997, 0, 0]);
    }

    #[test]
    fn preserve_each_prefix_and_count_every_skipped_child() {
        let input = [
            (1, Some(1)),
            (2, Some(1)),
            (3, Some(4)),
            (4, Some(4)),
            (5, Some(5)),
        ];
        for budget in 0..=6 {
            let mut nodes = input.to_vec();
            let mut missed = [0; 6];
            limit(&mut nodes, budget, &[], |parent| missed[parent] += 1);
            assert_eq!(nodes.len(), budget.min(input.len()));
            assert_eq!(missed.iter().sum::<usize>(), input.len() - nodes.len());
            for (parent, count) in missed.iter().enumerate() {
                let all: Vec<_> = input.iter().filter(|n| n.1 == Some(parent)).collect();
                let kept: Vec<_> = nodes.iter().filter(|n| n.1 == Some(parent)).collect();
                assert_eq!(kept, all[..all.len() - count]);
            }
        }
    }
}
