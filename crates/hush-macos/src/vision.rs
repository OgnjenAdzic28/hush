//! Text read from a window's pixels, for apps that draw their own interface.
//!
//! An app built on a GPU toolkit (egui, games, many editors) can show a full
//! interface while exposing almost nothing to Accessibility: FilmCraft, a
//! Premiere-style editor, lists a search field and a slider. Everything else
//! (panels, tabs, timecodes, clips) exists only as pixels. Apple's on-device
//! text recognition reads them: in fast mode, about 70 labels from a
//! 1600x980 window in 30 ms (macOS 27.2; accurate mode fails there with an
//! inference-engine error).
//!
//! This file only captures the picture and recognizes its text; the shared
//! reader (`hush_core::reader`) does the rest, the same on every platform.
//!
//! The picture is read at twice the window's size in points: on a 1x display
//! (Hush's lane is one) small interface text is too few pixels tall for fast
//! recognition; doubling it took FilmCraft from 61 mostly misspelled labels
//! to 72 mostly right ones.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

use hush_core::pixels::{Gray, ink_on_paper};
use hush_core::reader::{Read, Reader, Recognizer, TextLine, Word};
use hush_core::{Error, Rect, Result};
use objc2::rc::Retained;
use objc2::{AnyThread, msg_send};
use objc2_core_foundation::{CGPoint, CGRect, CGSize};
use objc2_core_graphics::CGImage;
use objc2_foundation::{NSArray, NSDictionary, NSError, NSRange};
use objc2_vision::{
    VNImageRequestHandler, VNRecognizeTextRequest, VNRecognizedText, VNRecognizedTextObservation,
    VNRectangleObservation, VNRequest, VNRequestTextRecognitionLevel,
};

use crate::capture;

// Vision loads its models on first use. Give it a head start while an
// app opens, without capturing a window or making a real read wait for us.
static STARTED: AtomicBool = AtomicBool::new(false);

pub(crate) fn prewarm() {
    if STARTED.load(Ordering::Relaxed) {
        return;
    }
    let _ = std::thread::Builder::new().spawn(|| {
        // Another launch or real read may have won the race.
        if STARTED.swap(true, Ordering::Relaxed) {
            return;
        }
        objc2::rc::autoreleasepool(|_| {
            if let Ok(blank) = capture::GrayImage::new(&[255; 128 * 64], 128, 64) {
                let _ = recognize(blank.image(), None);
            }
        });
    });
}

/// Each window's own reader, holding its last read, which the next read
/// builds on. One per window, so reading one window never waits on another.
static READERS: Mutex<Vec<(u32, Arc<Mutex<Reader>>)>> = Mutex::new(Vec::new());

/// Windows whose reader is kept.
const KEPT: usize = 16;

fn reader_for(window_id: u32) -> Arc<Mutex<Reader>> {
    let mut readers = READERS
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    if let Some(at) = readers.iter().position(|(id, _)| *id == window_id) {
        let entry = readers.remove(at);
        let reader = Arc::clone(&entry.1);
        readers.push(entry);
        return reader;
    }
    let reader = Arc::new(Mutex::new(Reader::default()));
    readers.push((window_id, Arc::clone(&reader)));
    let excess = readers.len().saturating_sub(KEPT);
    readers.drain(..excess);
    reader
}

/// What the window's pixels show.
pub(crate) fn read(window_id: u32, frame: Rect) -> Result<Read> {
    STARTED.store(true, Ordering::Relaxed);
    let (width, height) = ((frame.w * 2.0) as usize, (frame.h * 2.0) as usize);
    capture::with_picture(window_id, width, height, |_, gray| {
        let picture = Gray::new(width, height, gray)
            .ok_or_else(|| Error::Failed("the window's picture came back short".into()))?;
        let paper = ink_on_paper(&picture);
        let ink = capture::GrayImage::new(&paper, width, height)?;
        let reader = reader_for(window_id);
        let mut reader = reader
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        reader.read(
            u64::from(window_id),
            &picture,
            2,
            &Vision {
                ink: ink.image(),
                width,
                height,
            },
        )
    })?
}

/// Apple's text recognition on one captured picture, read as ink on paper
/// (see `ink_on_paper`): every tile's text dark on white, whatever its own
/// colors. On the reading benchmark (`bench/read`) that read 144 of 169
/// things a person sees in GnuCash and FilmCraft windows, against 142 for
/// reading the picture and the ink picture both, in one recognition instead
/// of two.
struct Vision<'a> {
    ink: &'a CGImage,
    width: usize,
    height: usize,
}

impl Vision<'_> {
    /// The lines the picture holds in rows `band` (all of it when `None`),
    /// boxes in the whole picture's pixels.
    fn lines(&self, band: Option<(usize, usize)>) -> Result<Vec<TextLine>> {
        let (width, height) = (self.width as f64, self.height as f64);
        // Vision's boxes are normalized to the region it read, origin at the
        // bottom left.
        let region = band.map(|(top, bottom)| CGRect {
            origin: CGPoint {
                x: 0.0,
                y: 1.0 - bottom as f64 / height,
            },
            size: CGSize {
                width: 1.0,
                height: (bottom - top) as f64 / height,
            },
        });
        let pixels = |b: CGRect| {
            let b = match region {
                Some(r) => CGRect {
                    origin: CGPoint {
                        x: r.origin.x + b.origin.x * r.size.width,
                        y: r.origin.y + b.origin.y * r.size.height,
                    },
                    size: CGSize {
                        width: b.size.width * r.size.width,
                        height: b.size.height * r.size.height,
                    },
                },
                None => b,
            };
            Rect {
                x: b.origin.x * width,
                y: (1.0 - b.origin.y - b.size.height) * height,
                w: b.size.width * width,
                h: b.size.height * height,
            }
        };
        let mut lines = Vec::new();
        for observation in recognize(self.ink, region)? {
            let Some(best) = observation.topCandidates(1).firstObject() else {
                continue;
            };
            lines.push(TextLine {
                // SAFETY: a plain getter on a live observation.
                frame: pixels(unsafe { observation.boundingBox() }),
                words: words(&best)
                    .into_iter()
                    .map(|(text, b)| Word {
                        text,
                        frame: pixels(b),
                    })
                    .collect(),
            });
        }
        Ok(lines)
    }
}

impl Recognizer for Vision<'_> {
    fn recognize(&self, band: Option<(usize, usize)>) -> Result<Vec<TextLine>> {
        self.lines(band)
    }
}

/// Fast text recognition on `image`, or on `region` of it, without language
/// correction (interface text is codes and numbers as much as words).
fn recognize(
    image: &CGImage,
    region: Option<CGRect>,
) -> Result<Vec<Retained<VNRecognizedTextObservation>>> {
    let request = VNRecognizeTextRequest::new();
    request.setRecognitionLevel(VNRequestTextRecognitionLevel::Fast);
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

/// The reading benchmark: real windows captured as Hush captures them, each
/// with what a person sees in it, scored against what the reader finds.
///
///   cargo test -p hush-macos --lib reading_benchmark -- --ignored --nocapture
#[cfg(test)]
mod reading_benchmark {
    use super::*;

    /// One thing a person sees, from a fixture's `.txt` file.
    enum Expected {
        Text(String),
        Disabled(String),
        Checkbox(String, bool),
    }

    fn expected(file: &str) -> Vec<Expected> {
        file.lines()
            .filter(|line| !line.trim().is_empty() && !line.starts_with('#'))
            .map(|line| {
                let (kind, rest) = line.split_once(' ').expect("kind, then what");
                match kind {
                    "text" => Expected::Text(rest.to_owned()),
                    "disabled" => Expected::Disabled(rest.to_owned()),
                    "checkbox" => {
                        let (what, state) = rest.rsplit_once(' ').expect("checkbox X on|off");
                        Expected::Checkbox(what.to_owned(), state == "on")
                    }
                    other => panic!("unknown kind {other}"),
                }
            })
            .collect()
    }

    #[test]
    #[ignore = "reads real pictures with Vision; run by hand"]
    fn reading_benchmark() {
        let dir = std::env::var_os("HUSH_READ_FIXTURES").map_or_else(
            || std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../bench/read/fixtures"),
            std::path::PathBuf::from,
        );
        let mut pictures: Vec<_> = std::fs::read_dir(&dir)
            .expect("bench/read/fixtures")
            .filter_map(|e| e.ok().map(|e| e.path()))
            .filter(|p| p.extension().is_some_and(|x| x == "png"))
            .collect();
        pictures.sort();
        let (mut found_all, mut total_all) = (0, 0);
        for picture in pictures {
            let Ok(truth) = std::fs::read_to_string(picture.with_extension("txt")) else {
                continue;
            };
            let started = std::time::Instant::now();
            let read = capture::with_png(&picture, |_, gray, width, height| {
                let picture = Gray::new(width, height, gray).expect("a whole picture");
                let paper = ink_on_paper(&picture);
                let ink = capture::GrayImage::new(&paper, width, height).expect("the ink picture");
                Reader::default().read(
                    0,
                    &picture,
                    2,
                    &Vision {
                        ink: ink.image(),
                        width,
                        height,
                    },
                )
            })
            .expect("the picture")
            .expect("a read");
            let took = started.elapsed();
            let mut texts: Vec<String> = read.labels.iter().map(|s| s.text.clone()).collect();
            for table in &read.tables {
                for row in &table.rows {
                    texts.extend(row.iter().map(|cell| cell.text.clone()));
                }
            }
            let (mut found, mut missed) = (0, Vec::new());
            let items = expected(&truth);
            for item in &items {
                let ok = match item {
                    Expected::Text(text) => texts.iter().any(|t| t == text),
                    // A box on the row of a label that reads `what`.
                    Expected::Checkbox(what, on) => read.boxes.iter().any(|drawn| {
                        let middle = drawn.frame.y + drawn.frame.h / 2.0;
                        drawn.checked == *on
                            && (drawn.label == *what
                                || read.labels.iter().any(|seen| {
                                    seen.text == *what
                                        && seen.frame.y <= middle
                                        && middle <= seen.frame.y + seen.frame.h
                                })
                                || read
                                    .tables
                                    .iter()
                                    .flat_map(|t| t.rows.iter().flatten())
                                    .any(|cell| {
                                        cell.text == *what
                                            && cell.frame.y <= middle
                                            && middle <= cell.frame.y + cell.frame.h
                                    }))
                    }),
                    // Not read yet: the reader has no notion of these.
                    Expected::Disabled(_) => false,
                };
                if ok {
                    found += 1;
                } else {
                    missed.push(match item {
                        Expected::Text(t) => format!("text {t}"),
                        Expected::Disabled(t) => format!("disabled {t}"),
                        Expected::Checkbox(t, on) => {
                            format!("checkbox {t} {}", if *on { "on" } else { "off" })
                        }
                    });
                }
            }
            let wanted: Vec<&str> = items
                .iter()
                .filter_map(|i| match i {
                    Expected::Text(t) => Some(t.as_str()),
                    _ => None,
                })
                .collect();
            let stray: Vec<&String> = texts
                .iter()
                .filter(|t| !wanted.contains(&t.as_str()))
                .collect();
            println!(
                "{}: {found}/{} in {took:?}",
                picture.file_stem().unwrap().to_string_lossy(),
                items.len()
            );
            println!("  missed: {missed:?}");
            println!("  read but not expected: {stray:?}");
            println!(
                "  boxes: {:?}",
                read.boxes
                    .iter()
                    .map(|b| (b.label.as_str(), b.checked))
                    .collect::<Vec<_>>()
            );
            found_all += found;
            total_all += items.len();
        }
        println!("ALL: {found_all}/{total_all}");
    }
}
