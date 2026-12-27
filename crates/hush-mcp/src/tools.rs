//! The tool list and how each call reaches the engine.
//!
//! The definitions ride on every model request and any change to them
//! throws away the client's prompt cache, so they are short and fixed for
//! the life of the server.

use hush_core::{Platform, Ref, ScriptLanguage, step, timeline};
use hush_engine::{Engine, ObserveOptions};
use serde_json::{Value, json};

use crate::base64;

pub(crate) fn list() -> Value {
    let act = format!(
        "Batch actions and edits. Each waits and resolves names anew. Stops on failure. Returns intermediate text and final changes. E.g. click i2, click Details, click Back, click i3. Use menu Tools > Word Count for menu paths. {}",
        step::SYNTAX
    );
    let timeline = format!(
        "Send timed keys and pointer events together (ms, background). {}",
        timeline::SYNTAX
    );
    let see = json!({"type": "boolean", "description": "Include screenshot"});
    let width = json!({"type":"integer","description":"Max screenshot width (default 960)"});
    json!([
        {
            "name": "apps",
            "description": "Running apps. Search includes installed.",
            "inputSchema": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Part of an app name"}}
            }
        },
        {
            "name": "observe",
            "description": "Window outline with refs for act (b3, t1). Later calls return changes. Use focus to unfold. Click or drag seen pixel labels (v refs).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "app": {"type": "string", "description": "App name, bundle id or pid"},
                    "window": {"type": "string", "description": "Part of a window title (default: main window)"},
                    "focus": {"type": "string", "description": "Unfold only this ref"},
                    "full": {"type": "boolean", "description": "Whole outline"},
                    "native": {"type": "boolean", "description": "Running app, no pixel labels. Named window needs a unique full title"},
                    "menus": {"type": "boolean", "description": "Menu commands and shortcuts"}
                },
                "required": ["app"]
            }
        },
        {
            "name": "act",
            "description": act,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "app": {"type": "string"},
                    "steps": {
                        "type": "array", "minItems": 1,
                        "description": "Mix commands and direct edits, e.g. [{\"field\":\"B3\",\"value\":\"42\"}, \"key cmd+s\"]",
                        "items": {"anyOf": [
                            {"type":"string"},
                            {"type":"object","properties":{
                                "field":{"type":"string","description":"Exact field name or cell address"},
                                "value":{"type":"string"}
                            },"required":["field","value"],"additionalProperties":false}
                        ]}
                    },
                    "window": {"type": "string"},
                    "native": {"type": "boolean", "description": "One exact native button or checkbox click or {field,value} edit. Named window needs a unique full title"},
                    "full": {"type": "boolean", "description": "Final outline with refs"},
                    "see": see, "width": width
                },
                "required": ["app", "steps"]
            }
        },
        {
            "name": "plan",
            "description": format!("Verify each step in one running app, exact window title and names. Stop on mismatch. {}", hush_core::plan::SYNTAX),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "app": {"type":"string"},
                    "window": {"type":"string"},
                    "steps": {"type":"array","items":{"type":"string"},"minItems":1,"maxItems":8}
                },
                "required": ["app","window","steps"],"additionalProperties":false
            }
        },
        {
            "name": "timeline",
            "description": timeline,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "app": {"type": "string"},
                    "events": {"type": "array", "items": {"type": "string"}},
                    "see": see, "width": width,
                    "window": {"type": "string"}
                },
                "required": ["app", "events"]
            }
        },
        {
            "name": "script",
            "description": "Run AppleScript (default) or JavaScript for Automation. Best for apps with a \
                scripting dictionary. Returns the result as text.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "app": {"type": "string"},
                    "source": {"type": "string"},
                    "language": {"type": "string", "enum": ["applescript", "javascript"]}
                },
                "required": ["app", "source"]
            }
        },
        {
            "name": "see",
            "description": "Screenshot of a window, or of one element by ref. Only for what the outline can't \
                show: canvases, video, images, charts.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "app": {"type": "string"},
                    "window": {"type": "string"},
                    "ref": {"type": "string"},
                    "width": width,
                    "view": {"type": "boolean", "description": "Instead: write an HTML page for the user showing what you see, each element boxed with its ref"}
                },
                "required": ["app"]
            }
        },
        {
            "name": "record",
            "description": "Record a window to MP4 for a demo: start, act, then call with stop. The video \
                shows an animated cursor at each action, in real time.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "app": {"type": "string"},
                    "window": {"type": "string"},
                    "stop": {"type": "boolean"},
                    "label": {"type": "string", "description": "Cursor name"},
                    "captions": {"type": "boolean", "description": "On stop: show each step as a caption"},
                    "out": {"type": "string", "description": "MP4 path"}
                },
                "required": ["app"]
            }
        }
    ])
}

/// Runs one tool call. Tool errors are results the model reads, not
/// protocol errors.
pub(crate) fn call<P: Platform>(engine: &mut Engine<P>, name: &str, args: &Value) -> Value {
    match run(engine, name, args) {
        Ok(content) => json!({"content": content, "isError": false}),
        Err(message) => json!({"content": [{"type": "text", "text": message}], "isError": true}),
    }
}

fn run<P: Platform>(engine: &mut Engine<P>, name: &str, args: &Value) -> Result<Value, String> {
    let text = |s: String| Ok(json!([{"type": "text", "text": s}]));
    let string = |key: &str| args.get(key).and_then(Value::as_str);
    let app = || string("app").ok_or_else(|| "app is required".to_owned());
    let reference = |key: &str| -> Result<Option<Ref>, String> {
        string(key)
            .map(|r| Ref::parse(r).ok_or_else(|| format!("{key} must be a ref like b3, got '{r}'")))
            .transpose()
    };
    let native = || match args.get("native") {
        None => Ok(false),
        Some(Value::Bool(true)) if args.get("window").is_some_and(|v| !v.is_string()) => {
            Err("native window must be a title")
        }
        Some(Value::Bool(enabled)) => Ok(*enabled),
        Some(_) => Err("native must be a boolean"),
    };
    let width = args
        .get("width")
        .and_then(Value::as_u64)
        .map_or(960, |w| w.clamp(200, 3840) as u32);
    match name {
        "apps" => text(engine.apps(string("query")).map_err(|e| e.to_string())?),
        "observe" if args.get("menus").and_then(Value::as_bool) == Some(true) => {
            text(engine.menus(app()?).map_err(|e| e.to_string())?)
        }
        "observe" => {
            let options = ObserveOptions {
                window: string("window"),
                focus: reference("focus")?,
                full: args.get("full").and_then(Value::as_bool).unwrap_or(false),
            };
            let outline = if native()? {
                engine.observe_native(app()?, options)
            } else {
                engine.observe(app()?, options)
            };
            text(outline.map_err(|e| e.to_string())?)
        }
        "plan" => {
            let title = string("window").ok_or("plan requires a window title")?;
            let steps = strings(args, "steps")?;
            let app = app()?;
            if args.as_object().is_none_or(|fields| fields.len() != 3) {
                return Err("plan takes only app, window and steps".into());
            }
            text(engine.plan(app, title, &steps).map_err(|e| e.to_string())?)
        }
        "act" | "timeline" => {
            let see = args.get("see").and_then(Value::as_bool) == Some(true);
            let app = app()?;
            let window = string("window");
            let (report, picture) = if name == "timeline" {
                let events = strings(args, "events")?;
                if !see {
                    return text(
                        engine
                            .timeline(app, window, &events)
                            .map_err(|e| e.to_string())?,
                    );
                }
                engine
                    .timeline_with_picture(app, window, &events, width)
                    .map_err(|e| e.to_string())?
            } else {
                let steps = action_steps(args)?;
                let native = native()?;
                let full = args.get("full").and_then(Value::as_bool) == Some(true);
                if !see {
                    return text(
                        engine
                            .act_with_options(app, window, &steps, native, full)
                            .map_err(|e| e.to_string())?,
                    );
                }
                engine
                    .act_with_picture(app, window, &steps, native, full, width)
                    .map_err(|e| e.to_string())?
            };
            match picture {
                Ok((image, scale)) => Ok(json!([
                    {"type": "text", "text": report + &scale_note(scale)},
                    {"type": "image", "data": base64::encode(&image.jpeg), "mimeType": "image/jpeg"}
                ])),
                Err(error) => text(format!("{report}# no screenshot: {error}\n")),
            }
        }
        "script" => {
            let language = match string("language") {
                None | Some("applescript") => ScriptLanguage::AppleScript,
                Some("javascript") => ScriptLanguage::JavaScript,
                Some(other) => {
                    return Err(format!(
                        "language must be applescript or javascript, got '{other}'"
                    ));
                }
            };
            let source = string("source").ok_or("source is required")?;
            text(
                engine
                    .script(app()?, source, language)
                    .map_err(|e| e.to_string())?,
            )
        }
        "see" if args.get("view").and_then(Value::as_bool) == Some(true) => {
            let app = app()?;
            let xray = engine
                .xray(app, string("window"), 1600)
                .map_err(|e| e.to_string())?;
            let name: String = app
                .chars()
                .map(|c| if c.is_ascii_alphanumeric() { c } else { '-' })
                .collect();
            let path = std::env::temp_dir().join(format!("hush-view-{name}.html"));
            std::fs::write(&path, xray.html())
                .map_err(|e| format!("couldn't write {}: {e}", path.display()))?;
            text(format!(
                "{} · {} elements · open it (or show it to the user) to see what you see in \"{}\"",
                path.display(),
                xray.marks.len(),
                xray.title
            ))
        }
        "see" => {
            let (image, scale, context) = engine
                .see_with_context(app()?, string("window"), reference("ref")?, width)
                .map_err(|e| e.to_string())?;
            let picture = json!({
                "type": "image",
                "data": base64::encode(&image.jpeg),
                "mimeType": "image/jpeg"
            });
            let note = context + &scale_note(scale);
            Ok(if note.is_empty() {
                json!([picture])
            } else {
                json!([{"type": "text", "text": note}, picture])
            })
        }
        "record" if args.get("stop").and_then(Value::as_bool) == Some(true) => text(
            engine
                .record_stop(
                    string("label"),
                    string("out"),
                    args.get("captions").and_then(Value::as_bool) == Some(true),
                )
                .map_err(|e| e.to_string())?,
        ),
        "record" => text(
            engine
                .record_start(app()?, string("window"))
                .map_err(|e| e.to_string())?,
        ),
        other => Err(format!("unknown tool '{other}'")),
    }
}

/// How to turn a place read off a scaled-down picture into click points;
/// empty for a picture that is 1:1 with them. Only a window's own picture
/// maps to `click X,Y`; one of an element is offset by where it sits.
fn scale_note(scale: f64) -> String {
    if (scale - 1.0).abs() < 0.01 {
        String::new()
    } else {
        format!("# 1 pixel of this picture is {scale:.2} window points: click X,Y takes points\n")
    }
}

fn action_steps(args: &Value) -> Result<Vec<String>, String> {
    args.get("steps")
        .and_then(Value::as_array)
        .ok_or("steps must be an array")?
        .iter()
        .enumerate()
        .map(|(i, step)| {
            if let Some(command) = step.as_str() {
                return Ok(command.to_owned());
            }
            if let Some(edit) = step.as_object().filter(|edit| edit.len() == 2)
                && let Some(name) = edit.get("field").and_then(Value::as_str)
                && !name.trim().is_empty()
                && let Some(value) = edit.get("value").and_then(Value::as_str)
            {
                return Ok(step::field_edit(name, value));
            }
            Err(format!(
                "step {} needs a command or a field name and string value",
                i + 1
            ))
        })
        .collect()
}

/// A list-of-strings argument.
fn strings(args: &Value, key: &str) -> Result<Vec<String>, String> {
    args.get(key)
        .and_then(Value::as_array)
        .ok_or_else(|| format!("{key} must be a list of strings"))?
        .iter()
        .map(|s| {
            s.as_str()
                .map(str::to_owned)
                .ok_or_else(|| format!("each of {key} must be a string"))
        })
        .collect()
}
