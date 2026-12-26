//! The app list is a snapshot. A batch can outlive several user switches.
use crate::{ax::Element, private};
use hush_core::{Error, Result};

pub(crate) fn in_front(pid: i32) -> Result<bool> {
    compare(pid, private::front_pid())
}

fn compare(pid: i32, current: Option<i32>) -> Result<bool> {
    current
        .map(|front| front == pid)
        .ok_or_else(|| Error::Failed("can't tell which app is in front".into()))
}

/// Process-addressed keys and menu commands still go to the key window
/// inside that process. Never redirect them to a different document.
pub(crate) fn check_window(app: &Element, target: &Element) -> Result<()> {
    let focused = app.element("AXFocusedWindow");
    if focused.as_ref() == Some(target)
        || focused.as_ref().is_some_and(|child| {
            child.string("AXRole").as_deref() == Some("AXSheet")
                && child.element("AXParent").as_ref() == Some(target)
        })
    {
        return Ok(());
    }
    Err(Error::Failed(
        "can't verify the target window holds the keyboard; check for a dialog or another document"
            .into(),
    ))
}

#[cfg(test)]
mod tests {
    #[test]
    fn focus_changes_in_both_directions_and_unknown_is_not_background() {
        let decisions: Vec<_> = [Some(7), Some(8), None, Some(7)]
            .into_iter()
            .map(|front| super::compare(7, front).ok())
            .collect();
        assert_eq!(decisions, [Some(true), Some(false), None, Some(true)]);
    }
}
