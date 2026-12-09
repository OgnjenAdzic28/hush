//! Text read from a window's pixels, for apps that draw their own interface.
//!
//! An app built on a GPU toolkit (egui, games, many editors) can show a full
//! interface while exposing almost nothing to Accessibility: FilmCraft, a
//! Premiere-style editor, lists a search field and a slider. Everything else
//! (panels, tabs, timecodes, clips) exists only as pixels. Apple's on-device
//! text recognition reads them: in fast mode, about 70 labels from a
//! 1600x980 window in 30 ms (macOS 27.2; accurate mode fails there with an
//! inference-engine error). Each label becomes a text element with its frame,
//! so the agent can click or drag it like any other element.
//!
//! The picture is read at twice the window's size in points: on a 1x display
//! (Hush's lane is one) small interface text is too few pixels tall for fast
//! recognition; doubling it took FilmCraft from 61 mostly misspelled labels
//! to 72 mostly right ones.

use std::hash::{DefaultHasher, Hash, Hasher};
use std::sync::Mutex;

use hush_core::{Error, Rect, Result};
use objc2::rc::Retained;
use objc2::{AnyThread, msg_send};
use objc2_core_foundation::CGRect;
use objc2_foundation::{NSArray, NSDictionary, NSError, NSRange};
use objc2_vision::{
    VNImageRequestHandler, VNRecognizeTextRequest, VNRecognizedText, VNRectangleObservation,
    VNRequest, VNRequestTextRecognitionLevel,
};

use crate::capture;
use hush_core::glyphs::Atlas;
use hush_core::pixels::{self, Gray};
use objc2_core_graphics::CGImage;

/// One label seen in the window.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Seen {
    pub(crate) text: String,
    /// Window-relative points.
    pub(crate) frame: Rect,
}

impl Seen {
    /// The same for the same label in the same place, so a label keeps its
    /// ref from one read to the next.
    pub(crate) fn id(&self) -> u64 {
        let mut hasher = DefaultHasher::new();
        self.text.hash(&mut hasher);
        ((self.frame.x / 8.0).round() as i64).hash(&mut hasher);
        ((self.frame.y / 8.0).round() as i64).hash(&mut hasher);
        hasher.finish()
    }
}

/// Labels this short are mostly icons misread as letters.
const MIN_CHARS: usize = 2;

/// What the window's pixels show: its labels, in reading order (rows top to
/// bottom, then left to right), and its tables, whose cells hold the labels
/// inside them.
pub(crate) struct Read {
    pub(crate) labels: Vec<Seen>,
    pub(crate) tables: Vec<SeenTable>,
}

/// A table drawn in the window: its rows top to bottom, the first being its
/// header when it has one, each with its cells left to right.
pub(crate) struct SeenTable {
    pub(crate) frame: Rect,
    pub(crate) rows: Vec<Vec<Seen>>,
}

/// What the last read of each window found, before its tables took their
/// labels, and a hash of each of its tiles (see `pixels::tiles`): the next
/// read redoes only the part that changed.
struct Cached {
    width: usize,
    height: usize,
    tiles: Vec<u64>,
    labels: Vec<Seen>,
    singles: Vec<Seen>,
    atlas: Atlas,
}

static CACHE: Mutex<Vec<(u32, Cached)>> = Mutex::new(Vec::new());

/// Windows whose last read is kept.
const CACHED_WINDOWS: usize = 16;

/// Past this share of the window, a change is read whole: one band costs
/// about as much as the window then.
const BAND_LIMIT: f64 = 0.6;

pub(crate) fn read(window_id: u32, frame: Rect) -> Result<Read> {
    let (width, height) = ((frame.w * 2.0) as usize, (frame.h * 2.0) as usize);
    let found = capture::with_picture(window_id, width, height, |image, gray| {
        let full = Gray::new(width, height, gray)
            .ok_or_else(|| Error::Failed("the window's picture came back short".into()))?;
        let tiles = pixels::tiles(&full);
        let cached = {
            let mut cache = CACHE
                .lock()
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            cache
                .iter()
                .position(|(id, _)| *id == window_id)
                .map(|at| cache.remove(at).1)
                .filter(|c| c.width == width && c.height == height)
        };
        let (labels, singles, atlas) = match cached {
            // The same picture: the same text.
            Some(c) if c.tiles == tiles => (c.labels, c.singles, c.atlas),
            Some(c) => match changed_band(&c.tiles, &tiles, width, height)
                .and_then(|band| whole_lines(band, &c.labels, &c.singles, height))
            {
                Some((top, bottom)) => {
                    // Points, as labels are.
                    let (band_top, band_bottom) = (top as f64 / 2.0, bottom as f64 / 2.0);
                    let outside = |seen: &Seen| {
                        seen.frame.y + seen.frame.h <= band_top || seen.frame.y >= band_bottom
                    };
                    let mut labels: Vec<Seen> = c.labels.into_iter().filter(outside).collect();
                    let mut singles: Vec<Seen> = c.singles.into_iter().filter(outside).collect();
                    let mut atlas = c.atlas;
                    recognize_into(
                        image,
                        &full,
                        frame,
                        Some((top, bottom)),
                        &mut labels,
                        &mut singles,
                        &mut atlas,
                    )?;
                    (labels, singles, atlas)
                }
                None => whole(image, &full, frame)?,
            },
            None => whole(image, &full, frame)?,
        };
        let mut cache = CACHE
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        cache.push((
            window_id,
            Cached {
                width,
                height,
                tiles,
                labels: labels.clone(),
                singles: singles.clone(),
                atlas: atlas.clone(),
            },
        ));
        let excess = cache.len().saturating_sub(CACHED_WINDOWS);
        cache.drain(..excess);
        drop(cache);
        let mut labels = labels;
        let tables = tables(&full, &atlas, &mut labels, &singles);
        Ok::<_, Error>((labels, tables))
    })??;
    Ok(Read {
        labels: in_reading_order(found.0),
        tables: found.1,
    })
}

/// The rows of pixels holding every changed tile, a tile more each side for
/// text that reaches past them; `None` when that's most of the window.
fn changed_band(
    before: &[u64],
    now: &[u64],
    width: usize,
    height: usize,
) -> Option<(usize, usize)> {
    let across = width.div_ceil(pixels::TILE);
    let rows: Vec<usize> = (0..now.len())
        .filter(|&i| before.get(i) != Some(&now[i]))
        .map(|i| i / across)
        .collect();
    let (first, last) = (*rows.iter().min()?, *rows.iter().max()?);
    let top = first.saturating_sub(1) * pixels::TILE;
    let bottom = ((last + 2) * pixels::TILE).min(height);
    ((bottom - top) as f64 <= height as f64 * BAND_LIMIT).then_some((top, bottom))
}

/// The band widened until no known label crosses its edges: a tile line can
/// cut through a line of text in an unchanged row next to the change, and
/// that line, dropped from the cache, would be read again cut in half.
/// `None` when it grows past `BAND_LIMIT`.
fn whole_lines(
    (mut top, mut bottom): (usize, usize),
    labels: &[Seen],
    singles: &[Seen],
    height: usize,
) -> Option<(usize, usize)> {
    loop {
        let (mut grew_top, mut grew_bottom) = (top, bottom);
        for seen in labels.iter().chain(singles) {
            // Pixels at twice the window's size, a pixel more each side.
            let first = (seen.frame.y * 2.0).floor().max(0.0) as usize;
            let last = ((seen.frame.y + seen.frame.h) * 2.0).ceil() as usize + 1;
            if first < top && last > top {
                grew_top = grew_top.min(first.saturating_sub(1));
            }
            if first < bottom && last > bottom {
                grew_bottom = grew_bottom.max(last.min(height));
            }
        }
        if (grew_top, grew_bottom) == (top, bottom) {
            break;
        }
        (top, bottom) = (grew_top, grew_bottom);
    }
    ((bottom - top) as f64 <= height as f64 * BAND_LIMIT).then_some((top, bottom))
}

/// Labels, single characters and letter shapes read from the whole picture.
fn whole(image: &CGImage, full: &Gray<'_>, frame: Rect) -> Result<(Vec<Seen>, Vec<Seen>, Atlas)> {
    let (mut labels, mut singles, mut atlas) = (Vec::new(), Vec::new(), Atlas::default());
    recognize_into(
        image,
        full,
        frame,
        None,
        &mut labels,
        &mut singles,
        &mut atlas,
    )?;
    Ok((labels, singles, atlas))
}

/// Reads the text in the picture, or in the band of pixel rows `band` only,
/// into `labels` (two characters or more), `singles` (kept for table cells:
/// alone, they're mostly icons) and `atlas` (each word's letter shapes).
fn recognize_into(
    image: &CGImage,
    full: &Gray<'_>,
    frame: Rect,
    band: Option<(usize, usize)>,
    labels: &mut Vec<Seen>,
    singles: &mut Vec<Seen>,
    atlas: &mut Atlas,
) -> Result<()> {
    let (width, height) = (full.width(), full.height());
    // Vision's boxes are normalized to the region it read, origin at the
    // bottom left; this maps one back onto the whole picture.
    let region = band.map(|(top, bottom)| CGRect {
        origin: objc2_core_foundation::CGPoint {
            x: 0.0,
            y: 1.0 - bottom as f64 / height as f64,
        },
        size: objc2_core_foundation::CGSize {
            width: 1.0,
            height: (bottom - top) as f64 / height as f64,
        },
    });
    let whole = |b: CGRect| match region {
        Some(r) => CGRect {
            origin: objc2_core_foundation::CGPoint {
                x: r.origin.x + b.origin.x * r.size.width,
                y: r.origin.y + b.origin.y * r.size.height,
            },
            size: objc2_core_foundation::CGSize {
                width: b.size.width * r.size.width,
                height: b.size.height * r.size.height,
            },
        },
        None => b,
    };
    let to_points = |b: CGRect| Rect {
        x: b.origin.x * frame.w,
        y: (1.0 - b.origin.y - b.size.height) * frame.h,
        w: b.size.width * frame.w,
        h: b.size.height * frame.h,
    };
    for observation in recognize(image, VNRequestTextRecognitionLevel::Fast, region)? {
        let Some(best) = observation.topCandidates(1).firstObject() else {
            continue;
        };
        // SAFETY: a plain getter on a live observation.
        let line = to_points(whole(unsafe { observation.boundingBox() }));
        let raw: Vec<(String, CGRect)> = words(&best)
            .into_iter()
            .map(|(w, b)| (w, whole(b)))
            .collect();
        for (word, b) in &raw {
            let px = |v: f64, size: usize| (v * size as f64).round().max(0.0) as usize;
            let (x, w) = (px(b.origin.x, width), px(b.size.width, width));
            let (y, h) = (
                px(1.0 - b.origin.y - b.size.height, height),
                px(b.size.height, height),
            );
            // A little wider than the word's box, which can clip its first and last letter.
            let columns = pixels::Span {
                start: x.saturating_sub(3),
                end: x + w + 3,
            };
            let rows = pixels::Span {
                start: y.saturating_sub(2),
                end: y + h + 2,
            };
            atlas.learn(full, columns, rows, word);
        }
        let words: Vec<(String, Rect)> = raw
            .into_iter()
            .map(|(word, b)| (word, to_points(b)))
            .collect();
        for (text, frame) in split_at_gaps(words, line) {
            match text.chars().filter(|c| c.is_alphanumeric()).count() {
                n if n >= MIN_CHARS => labels.push(Seen { text, frame }),
                1 => singles.push(Seen { text, frame }),
                _ => {}
            }
        }
    }
    Ok(())
}

/// The tables in the picture (`gray`, at twice the window's size), each cell
/// holding the labels whose middle is inside it, which leave `labels`. A cell
/// with something drawn in it and no label (a single character) is read on
/// its own.
fn tables(
    full: &Gray<'_>,
    atlas: &Atlas,
    labels: &mut Vec<Seen>,
    singles: &[Seen],
) -> Vec<SeenTable> {
    let (width, height) = (full.width(), full.height());
    let gray = full.pixels();
    // At the window's own size the search is four times as quick. Each pixel
    // keeps the darkest of its four: averaged, GnuCash's one-pixel column
    // lines faded below what counts as a line, and two columns went missing.
    let (half_w, half_h) = (width / 2, height / 2);
    let mut half = vec![0u8; half_w * half_h];
    for y in 0..half_h {
        for x in 0..half_w {
            let at = |dx: usize, dy: usize| gray[(2 * y + dy) * width + 2 * x + dx];
            half[y * half_w + x] = at(0, 0).min(at(1, 0)).min(at(0, 1)).min(at(1, 1));
        }
    }
    let Some(picture) = Gray::new(half_w, half_h, &half) else {
        return Vec::new();
    };
    let mut found = Vec::new();
    for table in pixels::tables(&picture, 1.0) {
        let span = |s: &pixels::Span| (s.start as f64, s.len() as f64);
        let mut rows = Vec::new();
        for row in &table.rows {
            let mut cells = Vec::new();
            for column in &table.columns {
                let ((x, w), (y, h)) = (span(column), span(row));
                let cell = Rect { x, y, w, h };
                let inside = |seen: &Seen| {
                    let (cx, cy) = (
                        seen.frame.x + seen.frame.w / 2.0,
                        seen.frame.y + seen.frame.h / 2.0,
                    );
                    cx >= cell.x && cx < cell.x + cell.w && cy >= cell.y && cy < cell.y + cell.h
                };
                let mut text: Vec<String> = Vec::new();
                labels.retain(|label| {
                    let keep = !inside(label);
                    if !keep {
                        text.push(label.text.clone());
                    }
                    keep
                });
                if text.is_empty() {
                    text.extend(singles.iter().filter(|s| inside(s)).map(|s| s.text.clone()));
                }
                if text.is_empty() && pixels::has_ink(&picture, *column, *row) {
                    // Inside the grid lines, in the full picture.
                    let twice = |s: &pixels::Span| pixels::Span {
                        start: 2 * s.start + 4,
                        end: (2 * s.end).saturating_sub(4),
                    };
                    text.extend(atlas.read(full, twice(column), twice(row)));
                }
                cells.push(Seen {
                    text: text.join(" "),
                    frame: cell,
                });
            }
            rows.push(cells);
        }
        let (first, last) = (table.columns[0], table.columns[table.columns.len() - 1]);
        let (top, bottom) = (table.rows[0], table.rows[table.rows.len() - 1]);
        found.push(SeenTable {
            frame: Rect {
                x: first.start as f64,
                y: top.start as f64,
                w: (last.end - first.start) as f64,
                h: (bottom.end - top.start) as f64,
            },
            rows,
        });
    }
    found
}

/// Text recognition on `image`, without language correction (interface text
/// is codes and numbers as much as words).
fn recognize(
    image: &CGImage,
    level: VNRequestTextRecognitionLevel,
    region: Option<CGRect>,
) -> Result<Vec<Retained<objc2_vision::VNRecognizedTextObservation>>> {
    let request = VNRecognizeTextRequest::new();
    request.setRecognitionLevel(level);
    request.setUsesLanguageCorrection(false);
    if let Some(region) = region {
        // SAFETY: a normalized rectangle inside the image.
        unsafe { request.setRegionOfInterest(region) };
    }
    // SAFETY: a live image and an empty options dictionary.
    let handler = unsafe {
        VNImageRequestHandler::initWithCGImage_options(
            VNImageRequestHandler::alloc(),
            image,
            &NSDictionary::new(),
        )
    };
    let as_request: Retained<VNRequest> =
        Retained::into_super(Retained::into_super(request.clone()));
    handler
        .performRequests_error(&NSArray::from_retained_slice(&[as_request]))
        .map_err(|e| Error::Failed(format!("text recognition failed: {e}")))?;
    Ok(request.results().map(|r| r.to_vec()).unwrap_or_default())
}

/// Each word of a recognized line with its normalized box. Vision returns
/// one line for labels that sit close together (the clips of a timeline),
/// and only the word boxes show where one label ends and the next begins.
fn words(text: &VNRecognizedText) -> Vec<(String, CGRect)> {
    let string = text.string().to_string();
    let mut out = Vec::new();
    let mut offset = 0usize; // in UTF-16 units, as NSRange counts
    for piece in string.split(' ') {
        let length = piece.encode_utf16().count();
        if !piece.is_empty() {
            let range = NSRange::new(offset, length);
            // SAFETY: `boundingBoxForRange:error:` takes an NSRange inside the
            // string and returns a rectangle observation or nil.
            let box_: Option<Retained<VNRectangleObservation>> = unsafe {
                msg_send![text, boundingBoxForRange: range, error: std::ptr::null_mut::<*mut NSError>()]
            };
            if let Some(b) = box_ {
                // SAFETY: a plain getter on a live observation.
                out.push((piece.to_owned(), unsafe { b.boundingBox() }));
            }
        }
        offset += length + 1;
    }
    out
}

/// Words grouped into labels: a gap wider than most of a line's height
/// between two words is a gap between two labels (a word space is about a
/// third of it).
fn split_at_gaps(words: Vec<(String, Rect)>, line: Rect) -> Vec<(String, Rect)> {
    if words.is_empty() {
        return vec![];
    }
    let mut labels: Vec<(String, Rect)> = Vec::new();
    for (word, frame) in words {
        match labels.last_mut() {
            Some((text, at)) if frame.x - (at.x + at.w) < line.h * 0.8 => {
                text.push(' ');
                text.push_str(&word);
                let right = (at.x + at.w).max(frame.x + frame.w);
                at.y = at.y.min(frame.y);
                at.h = at.h.max(frame.h);
                at.w = right - at.x;
            }
            _ => labels.push((word, frame)),
        }
    }
    labels
}

/// Rows are labels whose vertical centers are within half a line of each
/// other.
fn in_reading_order(mut seen: Vec<Seen>) -> Vec<Seen> {
    seen.sort_by(|a, b| a.frame.y.total_cmp(&b.frame.y));
    let mut rows: Vec<Vec<Seen>> = Vec::new();
    for label in seen {
        let center = label.frame.y + label.frame.h / 2.0;
        match rows.last_mut() {
            Some(row)
                if (row[0].frame.y + row[0].frame.h / 2.0 - center).abs()
                    < row[0].frame.h.max(label.frame.h) / 2.0 =>
            {
                row.push(label)
            }
            _ => rows.push(vec![label]),
        }
    }
    rows.into_iter()
        .flat_map(|mut row| {
            row.sort_by(|a, b| a.frame.x.total_cmp(&b.frame.x));
            row
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_band_grows_to_take_whole_lines_of_text() {
        // A label from y 30 to 44 points is 60 to 88 pixels: the band 64..128
        // cuts it, so it grows to start above it.
        let label = Seen {
            text: "Orchard".into(),
            frame: Rect {
                x: 0.0,
                y: 30.0,
                w: 50.0,
                h: 14.0,
            },
        };
        assert_eq!(
            whole_lines((64, 128), std::slice::from_ref(&label), &[], 1000),
            Some((59, 128))
        );
        // One entirely outside the band changes nothing.
        assert_eq!(whole_lines((96, 128), &[label], &[], 1000), Some((96, 128)));
    }

    fn at(text: &str, x: f64, y: f64) -> Seen {
        Seen {
            text: text.into(),
            frame: Rect {
                x,
                y,
                w: 40.0,
                h: 14.0,
            },
        }
    }

    #[test]
    fn labels_read_in_rows_left_to_right() {
        let order = in_reading_order(vec![
            at("Export", 280.0, 14.0),
            at("Clip", 20.0, 60.0),
            at("Import", 160.0, 16.0),
            at("Edit", 220.0, 12.0),
        ]);
        let texts: Vec<&str> = order.iter().map(|s| s.text.as_str()).collect();
        assert_eq!(texts, ["Import", "Edit", "Export", "Clip"]);
    }

    #[test]
    fn wide_gaps_split_a_line_into_labels() {
        let word = |text: &str, x: f64, w: f64| {
            (
                text.to_owned(),
                Rect {
                    x,
                    y: 10.0,
                    w,
                    h: 12.0,
                },
            )
        };
        let line = Rect {
            x: 0.0,
            y: 10.0,
            w: 400.0,
            h: 12.0,
        };
        let labels = split_at_gaps(
            vec![
                word("Video", 0.0, 30.0),
                word("1", 34.0, 6.0),
                word("Ocean.mp4", 80.0, 60.0),
            ],
            line,
        );
        let texts: Vec<&str> = labels.iter().map(|(t, _)| t.as_str()).collect();
        assert_eq!(texts, ["Video 1", "Ocean.mp4"]);
        assert_eq!(labels[0].1.w, 40.0);
    }

    #[test]
    fn a_label_keeps_its_id_when_it_barely_moves() {
        assert_eq!(
            at("Video 1", 100.0, 200.0).id(),
            at("Video 1", 101.0, 201.0).id()
        );
        assert_ne!(
            at("Video 1", 100.0, 200.0).id(),
            at("Video 2", 100.0, 200.0).id()
        );
    }
}
