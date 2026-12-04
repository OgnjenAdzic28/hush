//! Draws a recording's caption (see `hush_core::caption`) into one frame,
//! the same art as on macOS: a dark rounded bar centered near the bottom,
//! with the step in white.

use ab_glyph::{Font, PxScale, ScaleFont};
use hush_core::caption;
use tiny_skia::{FillRule, Pixmap, Stroke, Transform};

use crate::cursor_art::{blend_white, font, paint, rgba, rounded};

const TEXT_SIZE: f32 = 14.0 * 1.3;
/// Room left and right of the bar, and below it.
const MARGIN: f32 = 18.0;
/// About how wide one character is, for cutting a caption to the frame
/// before measuring it.
const CHAR_WIDTH: f32 = 9.5;

/// Draws `text` at `opacity` into `frame` (window pixels, y down).
pub(crate) fn draw(frame: &mut Pixmap, text: &str, opacity: f32) {
    // Without a font there is no caption to draw; the movie still has one.
    let Some(font) = font() else { return };
    let (width, height) = (frame.width() as f32, frame.height() as f32);
    let (pad_x, pad_y) = (14.0, 8.0);
    let room = ((width - 2.0 * (MARGIN + pad_x)) / CHAR_WIDTH).max(8.0) as usize;
    let text = caption::fit(text, room);
    let scaled = font.as_scaled(PxScale::from(TEXT_SIZE));
    let glyphs: Vec<_> = text.chars().map(|c| scaled.glyph_id(c)).collect();
    let text_width: f32 = glyphs.iter().map(|g| scaled.h_advance(*g)).sum::<f32>()
        + glyphs
            .windows(2)
            .map(|w| scaled.kern(w[0], w[1]))
            .sum::<f32>();
    let (ascent, descent) = (scaled.ascent(), -scaled.descent());
    let w = (text_width + pad_x * 2.0).min(width - MARGIN * 2.0);
    let h = ascent + descent + pad_y * 2.0;
    let (x, y) = ((width - w) / 2.0, height - MARGIN - h);
    let r = 10.0f32.min(h / 2.0);
    let bar = [(x, y, r), (x + w, y, r), (x + w, y + h, r), (x, y + h, r)];
    let Some(path) = rounded(&bar) else { return };
    let at = Transform::identity();
    frame.fill_path(
        &path,
        &paint(rgba((0.07, 0.07, 0.08), 0.88 * opacity)),
        FillRule::Winding,
        at,
        None,
    );
    frame.stroke_path(
        &path,
        &paint(rgba((1.0, 1.0, 1.0), 0.12 * opacity)),
        &Stroke::default(),
        at,
        None,
    );
    let mut caret = x + (w - text_width).max(pad_x * 2.0) / 2.0;
    let baseline = y + pad_y + ascent;
    let mut previous = None;
    for glyph_id in glyphs {
        if let Some(previous) = previous {
            caret += scaled.kern(previous, glyph_id);
        }
        previous = Some(glyph_id);
        let glyph =
            glyph_id.with_scale_and_position(scaled.scale(), ab_glyph::point(caret, baseline));
        caret += scaled.h_advance(glyph_id);
        let Some(outline) = font.outline_glyph(glyph) else {
            continue;
        };
        let bounds = outline.px_bounds();
        outline.draw(|gx, gy, coverage| {
            let fx = bounds.min.x as i64 + i64::from(gx);
            let fy = bounds.min.y as i64 + i64::from(gy);
            blend_white(frame, fx, fy, coverage * opacity);
        });
    }
}
