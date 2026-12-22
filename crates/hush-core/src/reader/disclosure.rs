//! A drawn tree can look like a flat list to a text recognizer. Annotate
//! the original row, without guessing whether the arrow is a click target.

use super::{Disclosure, Gray, Rect, Seen};
use std::collections::BTreeMap;

pub(super) fn find(picture: &Gray<'_>, scale: usize, labels: &[Seen]) -> BTreeMap<u64, Disclosure> {
    let mut arrows: Vec<(u64, Rect)> = Vec::new();
    for label in labels {
        let Some(frame) = beside(picture, scale, label.frame) else {
            continue;
        };
        // Only the first word to the right of the same arrow owns it.
        if !arrows
            .iter()
            .rev()
            .take_while(|(_, a)| a.y + 16.0 >= frame.y)
            .any(|(_, a)| aligned(*a, frame) && (a.center().1 - frame.center().1).abs() < 6.0)
        {
            arrows.push((label.id(), frame));
        }
    }
    // One isolated '>' could just be punctuation.
    arrows
        .iter()
        .filter(|(_, a)| {
            arrows.iter().any(|(_, b)| {
                let gap = (a.center().1 - b.center().1).abs();
                (12.0..=96.0).contains(&gap) && aligned(*a, *b)
            })
        })
        .map(|&(id, f)| {
            (
                id,
                if f.w > f.h {
                    Disclosure::Expanded
                } else {
                    Disclosure::Collapsed
                },
            )
        })
        .collect()
}

fn aligned(a: Rect, b: Rect) -> bool {
    (a.center().0 - b.center().0).abs() <= 2.0
}

// Scan at one sample per point. Allow space for an icon between arrow and text.
// Blank columns separate the arrow from the icon and give us the background,
// including on selected rows and in dark themes.
fn beside(picture: &Gray<'_>, scale: usize, label: Rect) -> Option<Rect> {
    const HEIGHT: usize = 17;
    let top = (label.center().1.round() as usize).checked_sub(HEIGHT / 2)?;
    if top + HEIGHT > picture.height() / scale {
        return None;
    }
    let end = (label.x.round() as usize).min(picture.width() / scale);
    let at = |x: usize, y: usize| picture.at(x * scale, (top + y) * scale);
    let mut edge = None;
    for x in end.saturating_sub(42)..end {
        let background = at(x, 0);
        if (1..HEIGHT).any(|y| (at(x, y) - background).abs() > 22) {
            continue;
        }
        let Some(left) = edge.replace(x) else {
            continue;
        };
        let w = x - left - 1;
        if !(4..=12).contains(&w) || (at(left, 0) - background).abs() > 15 {
            continue;
        }
        let ink = |i: usize, j: usize| (at(left + 1 + i, j) - background).abs() >= 32;
        let mut rows = (0..HEIGHT).filter(|&j| (0..w).any(|i| ink(i, j)));
        let Some(first) = rows.next() else { continue };
        let Some(last) = rows.next_back() else {
            continue;
        };
        let h = last - first + 1;
        if first == 0
            || last + 1 == HEIGHT
            || !(4..=12).contains(&h)
            || (first + last).abs_diff(HEIGHT - 1) > 6
        {
            continue;
        }
        let (long, short) = (w.max(h), w.min(h));
        if long < 7 || long < short + 2 || long > short * 2 + 2 {
            continue;
        }
        // Traverse the long axis. The ink must follow two diagonal arms
        // meeting at the far edge in the middle, with no stem or fill.
        let matches = (0..long).all(|i| {
            let expected = (2 * i.min(long - 1 - i) * (short - 1)) as f64 / (long - 1) as f64;
            let mut count = 0;
            for j in 0..short {
                let marked = if w > h {
                    ink(i, first + j)
                } else {
                    ink(j, first + i)
                };
                if marked {
                    if (j as f64 - expected).abs() > 2.0 {
                        return false;
                    }
                    count += 1;
                }
            }
            (1..=4).contains(&count)
        });
        if matches {
            return Some(Rect {
                x: (left + 1) as f64,
                y: (top + first) as f64,
                w: w as f64,
                h: h as f64,
            });
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::reader::{Read, elements};

    fn rows(scale: usize, marks: &[char]) -> Read {
        let mut pixels = vec![240; 84 * 96 * scale * scale];
        let mut labels = Vec::new();
        for (row, mark) in marks.iter().enumerate() {
            let y = 12 + row * 22;
            let mut paint = |x: usize, y: usize, shade: u8| {
                for dy in 0..scale {
                    for dx in 0..scale {
                        pixels[(y * scale + dy) * 84 * scale + x * scale + dx] = shade;
                    }
                }
            };
            let shade = if row == 0 {
                for j in y - 10..y + 10 {
                    for x in 0..84 {
                        paint(x, j, 50);
                    }
                }
                210
            } else {
                85
            };
            for i in 0..10 {
                let j = i.min(9 - i);
                for k in j..=j + 1 {
                    match mark {
                        '>' => paint(9 + k, y - 5 + i, shade),
                        'v' => paint(7 + i, y - 3 + k, shade),
                        '<' => paint(14 - k, y - 5 + i, shade),
                        '#' => {
                            for x in 9..15 {
                                paint(x, y - 5 + i, shade);
                            }
                        }
                        _ => {}
                    }
                }
            }
            labels.push(Seen {
                text: format!("Folder {row}"),
                frame: Rect {
                    x: 38.0,
                    y: y as f64 - 7.0,
                    w: 35.0,
                    h: 14.0,
                },
            });
        }
        let picture = Gray::new(84 * scale, 96 * scale, &pixels).unwrap();
        Read {
            disclosures: find(&picture, scale, &labels),
            labels,
            tables: vec![],
            boxes: vec![],
        }
    }

    #[test]
    fn drawn_tree_changes_state_without_changing_the_row_target() {
        for scale in [1, 2] {
            let before = elements(&rows(scale, &['>', '>']));
            let after = elements(&rows(scale, &['v', ' ', '>']));
            assert_eq!(before.len(), 2);
            assert_eq!(
                before[0].value.as_deref(),
                Some("collapsed tree row (select, then try Right or Shift+Right)")
            );
            assert_eq!(after[0].value.as_deref(), Some("expanded tree row"));
            assert_eq!(before[0].id, after[0].id);
            assert_eq!(before[0].frame, after[0].frame);
            assert_eq!(after[0].name, "Folder 0");
            assert_eq!(after[1].value, None);
            assert_eq!(
                after[2].value.as_deref(),
                Some("collapsed tree row (select, then try Right or Shift+Right)")
            );
        }
    }

    #[test]
    fn punctuation_reversed_arrows_and_rectangles_are_not_tree_controls() {
        for marks in [&['>', ' '], &['<', '<'], &['#', '#'], &['v', '#']] {
            assert!(rows(1, marks).disclosures.is_empty());
        }
    }
}
