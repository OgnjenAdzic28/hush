//! AppKit's open/save service exposes file URLs through AXContents of
//! each browser column. They are absent from the ordinary AXChildren walk.
//! Never send keys, or accept a selection based on a filename alone.
use crate::{act, ax::Element, cf};
use hush_core::{Error, Result};
use objc2_core_foundation::{CFArray, CFString, CFURL, CFURLPathStyle};
use std::{
    path::{Path, PathBuf},
    thread,
    time::{Duration, Instant},
};

fn id(el: &Element) -> String {
    el.string("AXIdentifier").unwrap_or_default()
}

fn until<T>(description: &str, mut read: impl FnMut() -> Option<T>) -> Result<T> {
    let deadline = Instant::now() + Duration::from_secs(3);
    loop {
        if let Some(found) = read() {
            return Ok(found);
        }
        if Instant::now() >= deadline {
            return Err(Error::Failed(format!("couldn't verify {description}")));
        }
        // Remote panel updates can be silent. Match the engine's condition poll.
        thread::sleep(Duration::from_millis(50));
    }
}

fn control(panel: &Element, wanted: &str) -> Option<Element> {
    let mut stack = vec![panel.clone()];
    for _ in 0..100 {
        let el = stack.pop()?;
        if id(&el) == wanted {
            return Some(el);
        }
        if matches!(
            el.string("AXRole").as_deref(),
            Some("AXGroup" | "AXSplitGroup" | "AXSheet" | "AXWindow" | "AXScrollArea")
        ) {
            stack.extend(el.elements("AXChildren"));
        }
    }
    None
}

fn url(row: &Element) -> Option<PathBuf> {
    std::iter::once(row.clone())
        .chain(row.elements("AXChildren"))
        .find_map(|el| {
            let value = el.value("AXURL").ok()?;
            let url = value.downcast_ref::<CFURL>()?;
            Some(PathBuf::from(
                url.file_system_path(CFURLPathStyle::CFURLPOSIXPathStyle)?
                    .to_string(),
            ))
        })
}

fn selected(list: &Element) -> Option<PathBuf> {
    let rows = list.elements("AXSelectedChildren");
    match &rows[..] {
        [row] => url(row),
        _ => None,
    }
}

fn columns(browser: &Element) -> Vec<Element> {
    browser
        .elements("AXColumns")
        .into_iter()
        .filter_map(|area| {
            area.elements("AXContents")
                .into_iter()
                .find(|el| el.string("AXRole").as_deref() == Some("AXList"))
        })
        .collect()
}

fn current_folder(lists: &[Element]) -> Option<PathBuf> {
    let (last, previous) = lists.split_last()?;
    if let Some(path) = last.elements("AXChildren").iter().take(8).find_map(url) {
        return path.parent().map(Path::to_owned);
    }
    previous
        .last()
        .and_then(selected)
        .filter(|path| path.is_dir())
}

fn select(list: &Element, path: &Path) -> Result<()> {
    let deadline = Instant::now() + Duration::from_secs(3);
    let row = list
        .elements("AXChildren")
        .into_iter()
        .take(2000)
        .take_while(|_| Instant::now() < deadline)
        .find(|row| url(row).as_deref() == Some(path))
        .ok_or_else(|| Error::NotFound("the picker doesn't list the requested path".into()))?;
    // AppKit can report unsupported even after applying AXSelectedChildren.
    let rows = CFArray::from_retained_objects(&[row.retained()]);
    let _ = act::set(list, "AXSelectedChildren", &rows);
    until("the exact selected URL", || {
        (selected(list).as_deref() == Some(path)).then_some(())
    })
}

fn navigate(browser: &Element, folder: &Path, verify: &dyn Fn() -> Result<()>) -> Result<()> {
    let deadline = Instant::now() + Duration::from_secs(8);
    while Instant::now() < deadline {
        let lists = columns(browser);
        let here = current_folder(&lists)
            .ok_or_else(|| Error::Failed("can't identify the picker's directory".into()))?;
        if here == folder {
            return Ok(());
        }
        let next = folder
            .ancestors()
            .find(|path| path.parent().is_some_and(|dir| here.starts_with(dir)));
        let next = next.ok_or_else(|| Error::Failed("no common directory".into()))?;
        let depth = here
            .ancestors()
            .position(|path| Some(path) == next.parent())
            .ok_or_else(|| Error::Failed("can't locate the enclosing directory".into()))?;
        let list = lists
            .iter()
            .rev()
            .nth(depth)
            .ok_or_else(|| Error::Failed("folder isn't exposed by the picker".into()))?;
        verify()?;
        select(list, next)?;
        until("folder navigation", || {
            (current_folder(&columns(browser)).as_deref() == Some(next)).then_some(())
        })?;
    }
    Err(Error::Failed("too many directory changes".into()))
}

pub(crate) fn complete(
    pid: i32,
    parent: &Element,
    path: &str,
    save: bool,
    check: &dyn Fn(&str) -> Result<()>,
) -> Result<()> {
    let path = Path::new(path);
    let name = path
        .file_name()
        .and_then(|s| s.to_str())
        .ok_or_else(|| Error::Failed("missing file name".into()))?;
    let folder = path
        .parent()
        .and_then(|p| p.canonicalize().ok())
        .filter(|p| p.is_dir())
        .ok_or_else(|| Error::NotFound("directory unavailable".into()))?;
    let path = folder.join(name);
    if save && !matches!(path.symlink_metadata(),Err(e) if e.kind()==std::io::ErrorKind::NotFound) {
        return Err(Error::Failed("won't replace an existing file".into()));
    }
    if !save && !path.symlink_metadata().is_ok_and(|m| m.is_file()) {
        return Err(Error::NotFound(
            "choose-file needs an existing regular file".into(),
        ));
    }
    let wanted = if save { "save-panel" } else { "open-panel" };
    let panel = if id(parent) == wanted {
        parent.clone()
    } else {
        let sheets: Vec<_> = parent
            .elements("AXChildren")
            .into_iter()
            .filter(|e| e.string("AXRole").as_deref() == Some("AXSheet"))
            .collect();
        match &sheets[..] {
            [sheet] if id(sheet) == wanted => sheet.clone(),
            _ => return Err(Error::Failed(format!("expected one native {wanted}"))),
        }
    };
    let app = Element::application(pid);
    let verify = || {
        if app.element("AXFocusedWindow").as_ref() != Some(&panel) || id(&panel) != wanted {
            return Err(Error::Failed(
                "the file panel no longer holds the keyboard".into(),
            ));
        }
        Ok(())
    };
    verify()?;
    let button = until("the panel's action button", || control(&panel, "OKButton"))?;
    let label = button
        .string("AXTitle")
        .filter(|s| !s.is_empty())
        .ok_or_else(|| Error::Failed("unnamed action button".into()))?;
    check(&label)?;
    if save
        && control(&panel, "ColumnView").is_none()
        && let Some(show) = control(&panel, "NS_OPEN_SAVE_DISCLOSURE_TRIANGLE")
        && show.string("AXValue").as_deref() == Some("0")
    {
        act::perform_action(&show, "AXPress")?;
    }
    let browser = until("the picker's column view", || control(&panel, "ColumnView"))?;
    verify()?;
    navigate(&browser, &folder, &verify)?;
    verify()?;
    let field = if save {
        let field = control(&panel, "saveAsNameTextField")
            .ok_or_else(|| Error::Failed("no save name field".into()))?;
        act::set(&field, "AXValue", &CFString::from_str(name))?;
        Some(field)
    } else {
        let lists = columns(&browser);
        select(
            lists
                .last()
                .ok_or_else(|| Error::Failed("file list closed".into()))?,
            &path,
        )?;
        None
    };
    until("an enabled action button", || {
        button
            .value("AXEnabled")
            .ok()
            .and_then(|v| cf::boolean(&v))
            .filter(|b| *b)
    })?;
    let lists = columns(&browser);
    let exact = match field {
        Some(field) => {
            field.string("AXValue").as_deref() == Some(name)
                && current_folder(&lists).as_deref() == Some(folder.as_path())
                && matches!(path.symlink_metadata(),Err(e) if e.kind()==std::io::ErrorKind::NotFound)
        }
        None => {
            lists.last().and_then(selected).as_ref() == Some(&path)
                && path.symlink_metadata().is_ok_and(|m| m.is_file())
        }
    };
    verify()?;
    if !exact || button.string("AXTitle").as_deref() != Some(&label) || id(&button) != "OKButton" {
        return Err(Error::Failed(
            "the selection or action changed before confirmation".into(),
        ));
    }
    act::perform_action(&button, "AXPress")?;
    until("file panel dismissal", || {
        (app.element("AXFocusedWindow").as_ref() != Some(&panel)
            && matches!(
                panel.value("AXRole"),
                Err(objc2_application_services::AXError::InvalidUIElement)
            )
            && app.responding())
        .then_some(())
    })
}
