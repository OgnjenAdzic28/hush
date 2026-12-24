//! Some controls offer the UI they normally reveal on hover through
//! Accessibility, even when the window predates this session.

use crate::{act, ax::Element, cf, pointer};
use hush_core::{Error, Result, platform::HoverDelivery};

pub(crate) fn hit(target: &act::Target<'_>, pid: i32, point: (f64, f64)) -> Option<Element> {
    let frame = target.window.frame;
    let (x, y) = (frame.x + point.0, frame.y + point.1);
    let element = Element::application(pid).at_point(x, y)?;
    if element.element("AXWindow").as_ref() != Some(target.window_element) {
        return None;
    }
    let pos = cf::point(element.value("AXPosition").ok().as_deref()?)?;
    let size = cf::size(element.value("AXSize").ok().as_deref()?)?;
    (x >= pos.x && x < pos.x + size.width && y >= pos.y && y < pos.y + size.height)
        .then_some(element)
}

fn visible(element: &Element) -> Option<bool> {
    cf::boolean(element.value("AXAlternateUIVisible").ok()?.as_ref())
}

pub(crate) fn show(
    element: &Element,
    window: &Element,
    target: &pointer::Target,
) -> Result<Option<HoverDelivery>> {
    if !element.has_action("AXShowAlternateUI") {
        return Ok(None);
    }
    if element.element("AXWindow").as_ref() != Some(window)
        || element.string("AXSubrole").as_deref() == Some("AXSecureTextField")
    {
        return Err(Error::Stale("hover target changed, observe again".into()));
    }
    if !pointer::can_cross(target) {
        return Ok(None);
    }
    if visible(element) != Some(true) {
        // After attempting an action we cannot tell whether a timeout means
        // the request was delivered. Never send a second gesture on failure.
        act::perform_action(element, "AXShowAlternateUI")?;
    }
    Ok(Some(if visible(element) == Some(true) {
        HoverDelivery::Revealed
    } else {
        HoverDelivery::Action
    }))
}
