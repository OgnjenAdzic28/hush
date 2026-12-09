//! Reading characters from pixels by their exact shape, learned from the
//! window itself.
//!
//! Text recognition reads words well but drops a character that stands alone
//! (GnuCash's reconcile column holds just `n`, `c` or `y`; Apple's recognizer
//! returns nothing for it in either mode). The same window draws those
//! letters inside words it does read, in the same font and size. So each
//! word read is split into its letters' shapes, and a lone character is
//! matched against them. Matching shapes needs no model and works the same on
//! every platform.

use crate::pixels::{Gray, Span};

/// One character's ink: which pixels of its tight box are drawn.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Glyph {
    width: usize,
    height: usize,
    ink: Vec<bool>,
}

/// How far from the background a pixel must be to count as ink. Antialiased
/// edges fall either side of it the same way in a word and alone, so a
/// letter's shape repeats exactly.
const INK: i32 = 60;

/// The glyphs drawn in a box (`columns` and `rows` of the picture), left to
/// right: runs of columns holding ink, split where a column holds none.
pub fn glyphs_in(picture: &Gray<'_>, columns: Span, rows: Span) -> Vec<(Span, Glyph)> {
    let (x1, y1) = (
        columns.end.min(picture.width()),
        rows.end.min(picture.height()),
    );
    let (x0, y0) = (columns.start.min(x1), rows.start.min(y1));
    if x1 <= x0 || y1 <= y0 {
        return Vec::new();
    }
    let background = most_common(picture, x0, x1, y0, y1);
    let inked = |x: usize, y: usize| (picture.at(x, y) - background).abs() > INK;
    let mut found = Vec::new();
    let mut start = None;
    for x in x0..=x1 {
        let any = x < x1 && (y0..y1).any(|y| inked(x, y));
        match (any, start) {
            (true, None) => start = Some(x),
            (false, Some(s)) => {
                start = None;
                let Some(top) = (y0..y1).find(|&y| (s..x).any(|xx| inked(xx, y))) else {
                    continue;
                };
                let bottom = (y0..y1)
                    .rev()
                    .find(|&y| (s..x).any(|xx| inked(xx, y)))
                    .unwrap_or(top)
                    + 1;
                let ink = (top..bottom)
                    .flat_map(|y| (s..x).map(move |xx| (xx, y)))
                    .map(|(xx, y)| inked(xx, y))
                    .collect();
                found.push((
                    Span { start: s, end: x },
                    Glyph {
                        width: x - s,
                        height: bottom - top,
                        ink,
                    },
                ));
            }
            _ => {}
        }
    }
    found
}

fn most_common(picture: &Gray<'_>, x0: usize, x1: usize, y0: usize, y1: usize) -> i32 {
    let mut counts = [0u32; 256];
    for y in y0..y1 {
        for x in x0..x1 {
            counts[picture.at(x, y) as usize] += 1;
        }
    }
    (0..256).max_by_key(|&v| counts[v]).unwrap_or(0) as i32
}

/// Letter shapes learned from one window's words.
#[derive(Clone, Debug, Default)]
pub struct Atlas {
    known: Vec<(char, Glyph)>,
}

/// The share of a glyph's pixels that must agree with a learned letter. Two
/// renderings of one letter agree on nearly all of them; `n` and `h`, or `c`
/// and `e`, differ in a whole stroke.
const MATCH: f64 = 0.9;

impl Atlas {
    /// Learns the letters of `text`, read in the box `columns` x `rows`, when
    /// the box splits into exactly one glyph per character (letters that
    /// touch, like an italic `rn`, teach nothing).
    pub fn learn(&mut self, picture: &Gray<'_>, columns: Span, rows: Span, text: &str) {
        let letters: Vec<char> = text.chars().filter(|c| !c.is_whitespace()).collect();
        let glyphs = glyphs_in(picture, columns, rows);
        if glyphs.len() != letters.len() {
            return;
        }
        for (letter, (_, glyph)) in letters.into_iter().zip(glyphs) {
            if !self.known.iter().any(|(c, g)| *c == letter && *g == glyph) {
                self.known.push((letter, glyph));
            }
        }
    }

    pub fn len(&self) -> usize {
        self.known.len()
    }

    pub fn is_empty(&self) -> bool {
        self.known.is_empty()
    }

    /// The text drawn in the box, when every glyph in it matches a learned
    /// letter; `None` when any doesn't.
    pub fn read(&self, picture: &Gray<'_>, columns: Span, rows: Span) -> Option<String> {
        let glyphs = glyphs_in(picture, columns, rows);
        if glyphs.is_empty() {
            return None;
        }
        let mut text = String::new();
        let mut last_end = None;
        for (span, glyph) in &glyphs {
            // A gap wider than a letter is a space.
            if let Some(end) = last_end
                && span.start - end > glyph.height / 2
            {
                text.push(' ');
            }
            text.push(self.letter(glyph)?);
            last_end = Some(span.end);
        }
        Some(text)
    }

    fn letter(&self, glyph: &Glyph) -> Option<char> {
        self.known
            .iter()
            .filter(|(_, known)| known.width == glyph.width && known.height == glyph.height)
            .map(|(c, known)| {
                let same = known
                    .ink
                    .iter()
                    .zip(&glyph.ink)
                    .filter(|(a, b)| a == b)
                    .count();
                (*c, same as f64 / glyph.ink.len().max(1) as f64)
            })
            .filter(|&(_, score)| score >= MATCH)
            .max_by(|a, b| a.1.total_cmp(&b.1))
            .map(|(c, _)| c)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Letters drawn as 5x7 bitmaps on a light background.
    const N: [&str; 7] = [
        "     ", "     ", "#### ", "#   #", "#   #", "#   #", "#   #",
    ];
    const C: [&str; 7] = [
        "     ", "     ", " ### ", "#    ", "#    ", "#    ", " ### ",
    ];
    const E: [&str; 7] = [
        "     ", "     ", " ### ", "#   #", "#####", "#    ", " ### ",
    ];

    fn canvas(w: usize, h: usize) -> Vec<u8> {
        vec![230u8; w * h]
    }

    fn draw(pixels: &mut [u8], w: usize, x: usize, y: usize, letter: &[&str; 7]) {
        for (dy, row) in letter.iter().enumerate() {
            for (dx, cell) in row.chars().enumerate() {
                if cell == '#' {
                    pixels[(y + dy) * w + x + dx] = 30;
                }
            }
        }
    }

    fn span(start: usize, end: usize) -> Span {
        Span { start, end }
    }

    #[test]
    fn a_lone_letter_is_read_from_the_words_around_it() {
        let (w, h) = (80, 30);
        let mut pixels = canvas(w, h);
        // The word "nce" at y 2..9, and alone: "c" at y 18..25.
        draw(&mut pixels, w, 2, 2, &N);
        draw(&mut pixels, w, 9, 2, &C);
        draw(&mut pixels, w, 16, 2, &E);
        draw(&mut pixels, w, 40, 18, &C);
        let picture = Gray::new(w, h, &pixels).unwrap();
        let mut atlas = Atlas::default();
        atlas.learn(&picture, span(0, 24), span(0, 12), "nce");
        assert_eq!(atlas.len(), 3);
        assert_eq!(
            atlas.read(&picture, span(30, 60), span(14, 28)).as_deref(),
            Some("c")
        );
    }

    #[test]
    fn an_unknown_shape_reads_as_nothing() {
        let (w, h) = (80, 30);
        let mut pixels = canvas(w, h);
        draw(&mut pixels, w, 2, 2, &N);
        draw(&mut pixels, w, 40, 18, &E);
        let picture = Gray::new(w, h, &pixels).unwrap();
        let mut atlas = Atlas::default();
        atlas.learn(&picture, span(0, 10), span(0, 12), "n");
        assert_eq!(atlas.read(&picture, span(30, 60), span(14, 28)), None);
    }

    #[test]
    fn a_word_that_doesnt_split_into_its_letters_teaches_nothing() {
        let (w, h) = (80, 30);
        let mut pixels = canvas(w, h);
        draw(&mut pixels, w, 2, 2, &N);
        draw(&mut pixels, w, 9, 2, &C);
        let picture = Gray::new(w, h, &pixels).unwrap();
        let mut atlas = Atlas::default();
        atlas.learn(&picture, span(0, 24), span(0, 12), "nce");
        assert!(atlas.is_empty());
    }
}
