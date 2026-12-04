//! Draws a recording's caption (see `hush_core::caption`) into one frame: a
//! dark rounded bar centered near the bottom, with the step in white.

use std::ffi::c_void;

use hush_core::caption;

type Ref = *mut c_void;

#[repr(C)]
#[derive(Clone, Copy)]
struct Point {
    x: f64,
    y: f64,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct Size {
    w: f64,
    h: f64,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct Rect {
    origin: Point,
    size: Size,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct Affine {
    a: f64,
    b: f64,
    c: f64,
    d: f64,
    tx: f64,
    ty: f64,
}

const TEXT_SIZE: f64 = 14.0;
/// Room left and right of the bar, and below it.
const MARGIN: f64 = 18.0;
/// About how wide one character of the caption font is, for cutting a
/// caption to the window before measuring it.
const CHAR_WIDTH: f64 = 7.6;

/// Draws `text` at `opacity` into a `width` by `height` window, in window
/// points with y pointing down.
///
/// # Safety
/// `context` must be a live CGContext set up that way.
pub(crate) unsafe fn draw(context: Ref, text: &str, opacity: f64, width: f64, height: f64) {
    let (pad_x, pad_y) = (14.0, 8.0);
    let room = ((width - 2.0 * (MARGIN + pad_x)) / CHAR_WIDTH).max(8.0) as usize;
    let text = caption::fit(text, room);
    // SAFETY: CoreText and CoreGraphics calls on objects created here and
    // released before returning; `context` is live per the contract.
    unsafe {
        let font = CTFontCreateUIFontForLanguage(3, TEXT_SIZE, std::ptr::null_mut());
        let string = cfstring(&text);
        let keys = [
            kCTFontAttributeName,
            kCTForegroundColorFromContextAttributeName,
        ];
        let values = [font, kCFBooleanTrue];
        let attributes = CFDictionaryCreate(
            std::ptr::null_mut(),
            keys.as_ptr(),
            values.as_ptr(),
            2,
            &raw const kCFTypeDictionaryKeyCallBacks,
            &raw const kCFTypeDictionaryValueCallBacks,
        );
        let attributed = CFAttributedStringCreate(std::ptr::null_mut(), string, attributes);
        let line = CTLineCreateWithAttributedString(attributed);
        let (mut ascent, mut descent, mut leading) = (0.0, 0.0, 0.0);
        let text_width = CTLineGetTypographicBounds(line, &mut ascent, &mut descent, &mut leading);
        let bar = Size {
            w: (text_width + pad_x * 2.0).min(width - MARGIN * 2.0),
            h: ascent + descent + pad_y * 2.0,
        };
        let frame = Rect {
            origin: Point {
                x: (width - bar.w) / 2.0,
                y: height - MARGIN - bar.h,
            },
            size: bar,
        };
        let path = CGPathCreateWithRoundedRect(frame, 10.0, 10.0, std::ptr::null());

        CGContextSaveGState(context);
        CGContextSetAlpha(context, opacity);
        let shadow = CGColorCreateSRGB(0.0, 0.0, 0.0, 0.35);
        CGContextSetShadowWithColor(context, Size { w: 0.0, h: 4.0 }, 12.0, shadow);
        CGContextAddPath(context, path);
        CGContextSetRGBFillColor(context, 0.07, 0.07, 0.08, 0.88);
        CGContextFillPath(context);
        CGColorRelease(shadow);
        CGContextRestoreGState(context);

        CGContextSaveGState(context);
        CGContextSetAlpha(context, opacity);
        CGContextAddPath(context, path);
        CGContextSetRGBStrokeColor(context, 1.0, 1.0, 1.0, 0.12);
        CGContextSetLineWidth(context, 1.0);
        CGContextStrokePath(context);
        CGContextSetRGBFillColor(context, 1.0, 1.0, 1.0, 1.0);
        // Upright text in this y-down space.
        CGContextSetTextMatrix(
            context,
            Affine {
                a: 1.0,
                b: 0.0,
                c: 0.0,
                d: -1.0,
                tx: 0.0,
                ty: 0.0,
            },
        );
        CGContextSetTextPosition(
            context,
            frame.origin.x + (bar.w - text_width).max(pad_x * 2.0) / 2.0,
            frame.origin.y + pad_y + ascent,
        );
        CTLineDraw(line, context);
        CGContextRestoreGState(context);

        CGPathRelease(path);
        CFRelease(line);
        CFRelease(attributed);
        CFRelease(attributes);
        CFRelease(string);
        CFRelease(font);
    }
}

unsafe fn cfstring(text: &str) -> Ref {
    let c = std::ffi::CString::new(text.replace('\0', "")).unwrap_or_default();
    // SAFETY: a valid C string; kCFStringEncodingUTF8.
    unsafe { CFStringCreateWithCString(std::ptr::null_mut(), c.as_ptr(), 0x0800_0100) }
}

#[link(name = "CoreGraphics", kind = "framework")]
unsafe extern "C" {
    fn CGContextSaveGState(c: Ref);
    fn CGContextRestoreGState(c: Ref);
    fn CGContextSetAlpha(c: Ref, alpha: f64);
    fn CGContextAddPath(c: Ref, path: Ref);
    fn CGContextFillPath(c: Ref);
    fn CGContextStrokePath(c: Ref);
    fn CGContextSetRGBFillColor(c: Ref, r: f64, g: f64, b: f64, a: f64);
    fn CGContextSetRGBStrokeColor(c: Ref, r: f64, g: f64, b: f64, a: f64);
    fn CGContextSetLineWidth(c: Ref, width: f64);
    fn CGContextSetShadowWithColor(c: Ref, offset: Size, blur: f64, color: Ref);
    fn CGContextSetTextMatrix(c: Ref, t: Affine);
    fn CGContextSetTextPosition(c: Ref, x: f64, y: f64);
    fn CGColorCreateSRGB(r: f64, g: f64, b: f64, a: f64) -> Ref;
    fn CGColorRelease(color: Ref);
    fn CGPathCreateWithRoundedRect(rect: Rect, w: f64, h: f64, t: *const Affine) -> Ref;
    fn CGPathRelease(path: Ref);
}

#[link(name = "CoreText", kind = "framework")]
unsafe extern "C" {
    static kCTFontAttributeName: Ref;
    static kCTForegroundColorFromContextAttributeName: Ref;
    fn CTFontCreateUIFontForLanguage(kind: u32, size: f64, language: Ref) -> Ref;
    fn CTLineCreateWithAttributedString(string: Ref) -> Ref;
    fn CTLineGetTypographicBounds(
        line: Ref,
        ascent: *mut f64,
        descent: *mut f64,
        leading: *mut f64,
    ) -> f64;
    fn CTLineDraw(line: Ref, context: Ref);
}

#[link(name = "CoreFoundation", kind = "framework")]
unsafe extern "C" {
    static kCFBooleanTrue: Ref;
    static kCFTypeDictionaryKeyCallBacks: c_void;
    static kCFTypeDictionaryValueCallBacks: c_void;
    fn CFRelease(object: Ref);
    fn CFStringCreateWithCString(allocator: Ref, text: *const i8, encoding: u32) -> Ref;
    fn CFAttributedStringCreate(allocator: Ref, text: Ref, attributes: Ref) -> Ref;
    fn CFDictionaryCreate(
        allocator: Ref,
        keys: *const Ref,
        values: *const Ref,
        count: isize,
        key_callbacks: *const c_void,
        value_callbacks: *const c_void,
    ) -> Ref;
}
