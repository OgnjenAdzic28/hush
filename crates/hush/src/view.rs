//! A local consumer can map a control to the very picture Hush captured for
//! it. Keep the window data out of the command's reply and the model context.

use std::fs::OpenOptions;
use std::io::{BufWriter, Write};

use hush_engine::XRay;
use serde_json::{Value, json};

pub(crate) fn write_json(view: &XRay, path: &str) -> Result<String, String> {
    let data = snapshot(view)?;
    // A screenshot can contain sensitive text. Don't follow a link, overwrite
    // a previous observation or inherit permissions from an existing file.
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    options
        .open(path)
        .and_then(|file| {
            let mut out = BufWriter::new(file);
            serde_json::to_writer(&mut out, &data)?;
            out.flush()
        })
        .map_err(|e| format!("couldn't write {path}: {e}"))?;
    Ok(format!("{path} · {} elements\n", view.marks.len()))
}

fn snapshot(view: &XRay) -> Result<Value, String> {
    let (width, height) = view.size;
    if ![width, height].iter().all(|n| n.is_finite() && *n > 0.0)
        || view.picture.width == 0
        || view.picture.height == 0
        || view.picture.jpeg.is_empty()
    {
        return Err("cannot map this window to a screenshot".into());
    }
    let mut elements = Vec::with_capacity(view.marks.len());
    for mark in &view.marks {
        let frame = mark
            .frame
            .map(|f| [f.x, f.y, f.w, f.h])
            .filter(|rect| rect.iter().all(|n| n.is_finite()));
        elements.push(json!({
            "ref": mark.r.to_string(),
            "depth": mark.depth,
            "line": mark.line,
            "frame": frame,
        }));
    }
    let mut data = json!({
        "version": 1,
        "app": view.app,
        "title": view.title,
        "window_points": [width, height],
        "image_pixels": [view.picture.width, view.picture.height],
    });
    data["elements"] = Value::Array(elements);
    data["jpeg_base64"] = Value::String(view.jpeg_base64());
    Ok(data)
}

#[cfg(test)]
mod tests {
    use super::*;
    use hush_core::{Image, Rect, Ref};
    use hush_engine::Mark;

    fn window() -> XRay {
        XRay {
            app: "Sketch".into(),
            title: "A \"draft\"".into(),
            size: (500.0, 300.0),
            picture: Image {
                jpeg: vec![255, 216, 255, 217],
                width: 1000,
                height: 600,
            },
            marks: vec![
                Mark {
                    r: Ref::parse("b3").unwrap(),
                    depth: 2,
                    line: "b3 button \"Zoom\"".into(),
                    frame: Some(Rect {
                        x: -1.5,
                        y: 4.0,
                        w: 50.0,
                        h: 20.0,
                    }),
                },
                Mark {
                    r: Ref::parse("t4").unwrap(),
                    depth: 3,
                    line: "t4 text \"10%\"".into(),
                    frame: None,
                },
            ],
        }
    }

    #[test]
    fn a_private_file_keeps_both_coordinate_spaces_and_unplaced_refs() {
        let path = std::env::temp_dir().join(format!("hush-view-{}.json", std::process::id()));
        let name = path.to_str().unwrap();
        let view = window();
        let reply = write_json(&view, name).unwrap();
        assert!(!reply.contains(&view.title));
        assert!(write_json(&view, name).is_err());
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            assert_eq!(path.metadata().unwrap().permissions().mode() & 0o077, 0);
        }
        let bytes = std::fs::read(&path).unwrap();
        std::fs::remove_file(path).unwrap();
        let data: Value = serde_json::from_slice(&bytes).unwrap();
        assert_eq!(data["version"], 1);
        assert_eq!(data["app"], view.app);
        assert_eq!(data["title"], view.title);
        assert_eq!(data["window_points"], json!([500.0, 300.0]));
        assert_eq!(data["image_pixels"], json!([1000, 600]));
        assert_eq!(data["jpeg_base64"], "/9j/2Q==");
        assert_eq!(
            data["elements"],
            json!([
                {"ref":"b3", "depth":2, "line":"b3 button \"Zoom\"", "frame":[-1.5, 4.0, 50.0, 20.0]},
                {"ref":"t4", "depth":3, "line":"t4 text \"10%\"", "frame":null}
            ])
        );
    }

    #[test]
    fn missing_geometry_never_turns_into_a_point_at_the_origin() {
        let mut view = window();
        view.marks[0].frame.as_mut().unwrap().x = f64::NAN;
        assert!(snapshot(&view).unwrap()["elements"][0]["frame"].is_null());
        view.size.0 = 0.0;
        assert!(snapshot(&view).is_err());
    }
}
