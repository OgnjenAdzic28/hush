//! The protocol against a one-window platform.

use std::io::Cursor;

use hush_core::{
    Actions, Activity, AppInfo, Error, Image, Node, Op, Platform, Rect, Result, Role,
    ScriptLanguage, Snapshot, States, WindowInfo, approx_tokens,
};
use hush_engine::Engine;
use serde_json::{Value, json};

#[derive(Default)]
struct One {
    fields: Vec<&'static str>,
    sibling: Option<&'static str>,
    read_id: std::cell::Cell<Option<u64>>,
    replace_on_show: bool,
    shown: std::cell::Cell<bool>,
    native_control: Option<(Role, States)>,
    edits: std::cell::RefCell<Vec<(u8, String)>>,
    played: std::cell::Cell<bool>,
    after_play: std::cell::Cell<u32>,
    replace_window: bool,
    dialog: bool,
    open_dialog: bool,
    close_dialog: bool,
    acted: std::cell::Cell<bool>,
}

impl Platform for One {
    type Handle = u8;

    fn apps(&self, _query: Option<&str>) -> Result<Vec<AppInfo>> {
        Ok(vec![AppInfo {
            name: "Notes".into(),
            pid: Some(5),
            id: None,
            path: None,
            frontmost: false,
        }])
    }

    fn windows(&self, _app: &AppInfo) -> Result<Vec<WindowInfo>> {
        let mut list = vec![WindowInfo {
            id: if self.replace_window && self.played.get() {
                2
            } else {
                1
            },
            title: "Notes".into(),
            frame: Rect {
                x: 0.0,
                y: 0.0,
                w: 400.0,
                h: 300.0,
            },
            main: true,
            minimized: false,
        }];
        if let Some(title) = self.sibling {
            list.insert(
                0,
                WindowInfo {
                    id: 9,
                    title: title.into(),
                    main: false,
                    ..list[0].clone()
                },
            );
        }
        if self.replace_on_show {
            list[0].minimized = !self.shown.get();
            if self.shown.get() {
                list[0].id = 7;
            }
        }
        let closing = self.close_dialog && !self.acted.get();
        if self.dialog || closing || (self.open_dialog && self.acted.get()) {
            list[0].main = !closing;
            list.push(WindowInfo {
                id: 2,
                title: "Save changes?".into(),
                main: closing,
                frame: Rect {
                    w: 200.,
                    h: 160.,
                    ..list[0].frame
                },
                minimized: false,
            });
            list.push(WindowInfo {
                id: 3,
                title: "Minimized".into(),
                minimized: true,
                ..list[1].clone()
            });
        }
        Ok(list)
    }

    fn read(&self, app: &AppInfo, window: &WindowInfo) -> Result<Snapshot<u8>> {
        if self.close_dialog && self.acted.get() && window.id == 2 {
            return Err(Error::Stale("dialog closed".into()));
        }
        let node = |handle, role, name: &str, parent| Node {
            handle,
            role,
            name: name.into(),
            value: None,
            frame: None,
            states: States::default(),
            actions: Actions::PRESS,
            parent,
            unread: 0,
        };
        let mut nodes = vec![
            node(0, Role::Window, "Notes", None),
            node(1, Role::Button, "New", Some(0)),
        ];
        for (i, name) in self.fields.iter().enumerate() {
            let mut field = node(2 + i as u8, Role::TextField, name, Some(0));
            field.actions = Actions::SET_VALUE;
            nodes.push(field);
        }
        Ok(Snapshot::new(
            app.clone(),
            window.clone(),
            nodes,
            Vec::new(),
        ))
    }

    fn read_native(&self, app: &AppInfo, window: &WindowInfo) -> Result<Snapshot<u8>> {
        self.read_id.set(Some(window.id));
        let mut result = self.read(app, window)?;
        result.nodes[1].name = "Native only".into();
        if let Some((role, states)) = self.native_control {
            result.nodes[1].role = role;
            result.nodes[1].states = states;
        }
        Ok(result)
    }

    fn show_out_of_sight(&self, _app: &AppInfo, _window: &WindowInfo) -> Result<()> {
        if !self.replace_on_show {
            return Err(Error::Unsupported("minimized".into()));
        }
        self.shown.set(true);
        Ok(())
    }

    fn activity(&self, _app: &AppInfo) -> Activity {
        if self.played.get() {
            self.after_play.set(self.after_play.get() + 1);
        }
        Activity::default()
    }

    fn perform(&self, _app: &AppInfo, _window: &WindowInfo, op: Op<'_, u8>) -> Result<()> {
        if let Op::SetValue(handle, value) = op {
            self.edits.borrow_mut().push((*handle, value.to_owned()));
        }
        self.acted.set(true);
        Ok(())
    }

    fn play(
        &self,
        _app: &AppInfo,
        _window: &WindowInfo,
        events: &[hush_core::Timed],
    ) -> Result<hush_core::Played> {
        self.played.set(true);
        Ok(hush_core::Played {
            late: vec![std::time::Duration::ZERO; events.len()],
        })
    }

    fn capture(&self, window: &WindowInfo, _region: Option<Rect>, max_width: u32) -> Result<Image> {
        if self.close_dialog {
            assert_eq!(window.id, 1);
        }
        if self.open_dialog {
            assert_eq!(
                window.id, 2,
                "captured the parent instead of its new dialog"
            );
        }
        if self.played.get() {
            assert!(
                self.after_play.get() > 1,
                "captured before checking app activity"
            );
        }
        Ok(Image {
            jpeg: vec![0xFF, 0xD8, 0xFF],
            width: max_width,
            height: max_width * 3 / 4,
        })
    }

    fn script(&self, _app: &AppInfo, source: &str, _language: ScriptLanguage) -> Result<String> {
        if source.is_empty() {
            Err(Error::Failed("empty".into()))
        } else {
            Ok(source.to_uppercase())
        }
    }
}

fn exchange(messages: &[Value]) -> Vec<Value> {
    let input: String = messages.iter().map(|m| format!("{m}\n")).collect();
    let mut output = Vec::new();
    crate::serve(
        &mut Engine::new(One::default()),
        Cursor::new(input),
        &mut output,
    )
    .unwrap();
    String::from_utf8(output)
        .unwrap()
        .lines()
        .map(|line| serde_json::from_str(line).unwrap())
        .collect()
}

fn call(id: u32, name: &str, arguments: Value) -> Value {
    json!({"jsonrpc": "2.0", "id": id, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
}

#[test]
fn a_session_initializes_lists_tools_and_calls_them() {
    let replies = exchange(&[
        json!({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}),
        json!({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json!({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        call(3, "observe", json!({"app": "Notes"})),
        call(4, "act", json!({"app": "Notes", "steps": ["click b1"]})),
        call(5, "see", json!({"app": "Notes"})),
        call(6, "act", json!({"app": "Notes", "steps": ["fly"]})),
        call(
            7,
            "timeline",
            json!({"app": "Notes", "events": ["0 tap a", "x up a"]}),
        ),
        call(
            8,
            "act",
            json!({"app": "Notes", "steps": ["click b1"], "see": true}),
        ),
        call(9, "see", json!({"app": "Notes", "width": 200})),
    ]);
    assert_eq!(replies.len(), 9, "the notification gets no reply");
    // The 400-point window as a 200-pixel picture says how to click on it.
    let scaled = &replies[8]["result"]["content"];
    assert!(
        scaled[0]["text"]
            .as_str()
            .unwrap()
            .contains("is 2.00 window points")
    );
    assert_eq!(scaled[1]["type"], "image");
    let seen = &replies[7]["result"]["content"];
    assert!(seen[0]["text"].as_str().unwrap().starts_with("# 1/1 steps"));
    assert_eq!(seen[1]["type"], "image");
    assert_eq!(seen[1]["data"], "/9j/");
    assert_eq!(replies[0]["result"]["protocolVersion"], "2025-03-26");
    let names: Vec<&str> = replies[1]["result"]["tools"]
        .as_array()
        .unwrap()
        .iter()
        .map(|t| t["name"].as_str().unwrap())
        .collect();
    assert_eq!(
        names,
        [
            "apps", "observe", "act", "plan", "timeline", "script", "see", "record"
        ]
    );
    assert!(
        replies[2]["result"]["content"][0]["text"]
            .as_str()
            .unwrap()
            .contains("b1 button \"New\"")
    );
    assert!(
        replies[3]["result"]["content"][0]["text"]
            .as_str()
            .unwrap()
            .starts_with("# 1/1 steps")
    );
    assert_eq!(replies[4]["result"]["content"][0]["data"], "/9j/");
    assert_eq!(replies[5]["result"]["isError"], true);
    assert!(
        replies[5]["result"]["content"][0]["text"]
            .as_str()
            .unwrap()
            .contains("unknown step")
    );
    assert_eq!(replies[6]["result"]["isError"], true);
    assert!(
        replies[6]["result"]["content"][0]["text"]
            .as_str()
            .unwrap()
            .contains("line 2")
    );
}

#[test]
fn actions_and_timelines_only_include_a_scaled_picture_when_requested() {
    for (tool, params) in [
        (
            "act",
            json!({"app":"Notes","steps":["click button \"New\""]}),
        ),
        ("timeline", json!({"app":"Notes","events":["0 move 30,20"]})),
    ] {
        let mut args = params;
        args["width"] = json!(200);
        let plain = call(1, tool, args.clone());
        args["see"] = json!(true);
        let replies = exchange(&[plain, call(2, tool, args)]);
        assert_eq!(replies[0]["result"]["isError"], false);
        assert_eq!(replies[0]["result"]["content"].as_array().unwrap().len(), 1);
        let result = &replies[1]["result"]["content"];
        assert!(
            result[0]["text"]
                .as_str()
                .unwrap()
                .contains("2.00 window points"),
            "{result}"
        );
        assert_eq!(result[1]["data"], "/9j/");
    }
}

#[test]
fn plan_never_falls_back_to_an_unverified_action() {
    let mut engine = Engine::new(One {
        fields: vec!["Name"],
        ..One::default()
    });
    let step = r#"set field "Name" "Ada""#;
    for args in [
        json!({"app":"Notes","steps":[step]}),
        json!({"app":"Notes","window":"Notes","steps":[step],"confirm":true}),
        json!({"app":"Notes","window":"Notes","steps":[step, {"field":"x","value":"y"}]}),
    ] {
        assert_eq!(
            crate::tools::call(&mut engine, "plan", &args)["isError"],
            true
        );
    }
    assert!(!engine.platform().acted.get());
    let args = json!({"app":"Notes","window":"Notes","steps":[step]});
    let reply = crate::tools::call(&mut engine, "plan", &args);
    assert_eq!(reply["isError"], true);
    assert!(reply.to_string().contains("may have run"), "{reply}");
    assert_eq!(engine.platform().edits.borrow().len(), 1);
}

#[test]
fn the_tool_definitions_stay_small() {
    let tools = serde_json::to_string(&crate::tools::list()).unwrap();
    let tokens = approx_tokens(&tools);
    println!("tool definitions: {tokens} tokens");
    assert!(tokens < 1500, "tool definitions grew to {tokens} tokens");
}

#[test]
fn unknown_methods_and_bad_json_are_protocol_errors() {
    let replies = exchange(&[json!({"jsonrpc": "2.0", "id": 9, "method": "resources/list"})]);
    assert_eq!(replies[0]["error"]["code"], -32601);
    let mut engine = Engine::new(One::default());
    assert_eq!(
        crate::handle(&mut engine, "{not json").unwrap()["error"]["code"],
        -32700
    );
}

#[test]
fn native_observation_is_scoped_to_one_request() {
    let replies = exchange(&[
        call(1, "observe", json!({"app": "Notes", "native": true})),
        call(2, "observe", json!({"app": "Notes", "full": true})),
    ]);
    let text = |i: usize| replies[i]["result"]["content"][0]["text"].as_str().unwrap();
    assert!(text(0).contains("Native only"));
    assert!(text(1).contains("New"));
    assert!(!text(1).contains("Native only"));
}

#[test]
fn native_observe_and_act_require_the_same_unique_full_title() {
    for (other, requested, accept) in [
        ("Notes copy", json!("Notes"), true),
        ("Notes copy", json!("Not"), false),
        ("Notes copy", json!("notes"), false),
        ("Notes", json!("Notes"), false),
        ("Notes copy", json!(1), false),
        ("Notes copy", Value::Null, false),
    ] {
        let mut engine = Engine::new(One {
            sibling: Some(other),
            fields: vec!["Title"],
            ..One::default()
        });
        let mut args = json!({"app":"Notes","native":true,"window":requested});
        let observation = crate::tools::call(&mut engine, "observe", &args);
        assert_eq!(observation["isError"] == true, !accept, "{observation}");
        assert_eq!(engine.platform().read_id.get(), accept.then_some(1));
        args["steps"] = json!([{"field":"Title","value":"Example"}]);
        let edit = crate::tools::call(&mut engine, "act", &args);
        assert_eq!(edit["isError"] == true, !accept, "{edit}");
        assert_eq!(engine.platform().acted.get(), accept);
        assert_eq!(engine.platform().read_id.get(), accept.then_some(1));
    }
}

#[test]
fn native_action_rejects_a_replacement_while_showing_a_minimized_window() {
    let mut engine = Engine::new(One {
        replace_on_show: true,
        fields: vec!["Title"],
        ..One::default()
    });
    let reply = crate::tools::call(
        &mut engine,
        "act",
        &json!({"app":"Notes","native":true,"window":"Notes","steps":[{"field":"Title","value":"Example"}]}),
    );
    assert_eq!(reply["isError"], true);
    assert!(engine.platform().shown.get());
    assert!(!engine.platform().acted.get());
}

#[test]
fn ordinary_actions_still_allow_part_of_a_title() {
    let mut engine = Engine::new(One::default());
    let reply = crate::tools::call(
        &mut engine,
        "act",
        &json!({"app":"Notes","window":"OT","steps":["click b1"]}),
    );
    assert!(engine.platform().acted.get(), "{reply}");
}

#[test]
fn native_button_click_requires_one_exact_match() {
    let press = |i, steps: Vec<&str>| {
        call(
            i,
            "act",
            json!({"app":"Notes", "native":true, "steps":steps}),
        )
    };
    let replies = exchange(&[
        press(1, vec![r#"click button "Native only""#]),
        press(2, vec![r#"click button "Native""#]),
        press(3, vec![r#"click button "New""#]),
        press(4, vec!["click b1"]),
        press(5, vec![r#"click button "Native only""#, "click b1"]),
        call(
            6,
            "act",
            json!({"app":"Notes", "steps":[r#"click button "New""#]}),
        ),
    ]);
    for (i, reply) in replies.iter().enumerate() {
        let text = reply["result"]["content"][0]["text"].as_str().unwrap();
        assert_eq!(
            text.starts_with("# 1/1 steps"),
            matches!(i, 0 | 5),
            "{reply}"
        );
    }
}

#[test]
fn exact_native_edits_use_the_current_tree_and_keep_literals() {
    let mut engine = Engine::new(One {
        fields: vec!["Title", "A10", "Room", " Room "],
        ..One::default()
    });
    let value = " {title} \"June\"\nA\\B\t ";
    for name in ["A1", "Room", "TITLE", "Title"] {
        let reply = crate::tools::call(
            &mut engine,
            "act",
            &json!({"app":"Notes", "native":true, "full":true,
                    "steps":[{"field":name,"value":value}]}),
        );
        let text = reply["content"][0]["text"].as_str().unwrap();
        assert_eq!(text.starts_with("# 1/1 steps"), name == "Title", "{reply}");
        assert_eq!(engine.platform().acted.get(), name == "Title");
        if name == "Title" {
            assert!(text.contains("Native only"), "{reply}");
        } else {
            assert!(!text.contains("June"), "{reply}");
        }
    }
    assert_eq!(*engine.platform().edits.borrow(), [(2, value.to_owned())]);
}

#[test]
fn malformed_native_flag_never_falls_back_to_an_ordinary_edit() {
    let mut engine = Engine::new(One {
        fields: vec!["Title"],
        ..One::default()
    });
    for native in [json!("true"), json!(1), Value::Null] {
        let reply = crate::tools::call(
            &mut engine,
            "act",
            &json!({"app":"Notes", "native":native, "steps":[{"field":"Title","value":"x"}]}),
        );
        assert_eq!(reply["isError"], true);
        assert!(!engine.platform().acted.get());
    }
}

#[test]
fn native_checkbox_requires_the_exact_role_and_a_fresh_available_control() {
    for state in [States::DISABLED, States::BUSY, States::default()] {
        let mut engine = Engine::new(One {
            fields: vec!["Title"],
            native_control: Some((Role::CheckBox, state)),
            ..One::default()
        });
        let step = r#"click checkbox "Native only""#;
        assert!(
            engine
                .act_native_button("Notes", None, &[step.into()])
                .is_err()
        );
        for request in [
            json!(["click c1"]),
            json!([r#"click checkbox "Native""#]),
            json!([r#"click button "Native only""#]),
            json!([step, step]),
            json!([r#"set field "Title" "unexpected""#]),
            json!([r#"set-exact field "Title" "{kept}""#]),
        ] {
            crate::tools::call(
                &mut engine,
                "act",
                &json!({"app":"Notes","native":true,"steps":request}),
            );
            assert!(!engine.platform().acted.get());
        }
        let response = crate::tools::call(
            &mut engine,
            "act",
            &json!({"app":"Notes","native":true,"steps":[step],"see":true}),
        );
        assert_eq!(
            engine.platform().acted.get(),
            state == States::default(),
            "{response}"
        );
    }
}

#[test]
fn a_replacement_window_is_never_captured_after_a_timeline() {
    let mut engine = Engine::new(One {
        replace_window: true,
        ..One::default()
    });
    let input = call(
        1,
        "timeline",
        json!({"app":"Notes","events":["0 move 30,20"],"see":true}),
    );
    let reply = crate::handle(&mut engine, &input.to_string()).unwrap();
    let content = &reply["result"]["content"];
    assert_eq!(content.as_array().unwrap().len(), 1);
    let report = content[0]["text"].as_str().unwrap();
    assert!(
        report.contains("played") && report.contains("no screenshot"),
        "{report}"
    );
}

#[test]
fn screenshot_names_the_selected_window_and_pending_dialog() {
    let mut engine = Engine::new(One {
        dialog: true,
        ..One::default()
    });
    let input = call(
        1,
        "see",
        json!({"app":"Notes","window":"Notes","width":200}),
    );
    let reply = crate::handle(&mut engine, &input.to_string()).unwrap();
    let content = &reply["result"]["content"];
    let text = content[0]["text"].as_str().unwrap();
    assert!(
        text.contains("Notes") && text.contains("Save changes?"),
        "{text}"
    );
    assert!(
        text.contains("newer window") && text.contains("2.00 window points"),
        "{text}"
    );
    assert!(!text.contains("Minimized"));
    assert_eq!(content[1]["data"], "/9j/");
}

#[test]
fn a_full_act_keeps_the_outcome_and_returns_unchanged_controls() {
    let replies = exchange(&[
        call(1, "observe", json!({"app":"Notes"})),
        call(
            2,
            "act",
            json!({"app":"Notes","steps":["click b1"],"full":true}),
        ),
        call(3, "act", json!({"app":"Notes","steps":["click b1"]})),
        call(
            4,
            "act",
            json!({"app":"Notes","steps":["click b1"],"native":true,"full":true}),
        ),
    ]);
    let report = |i: usize| replies[i]["result"]["content"][0]["text"].as_str().unwrap();
    assert!(
        report(1).contains("1/1 steps") && report(1).contains("no visible change"),
        "{}",
        report(1)
    );
    assert!(report(1).contains("b1 button \"New\""), "{}", report(1));
    assert!(!report(2).contains("b1 button") && report(2).contains("no visible change"));
    assert_eq!(replies[3]["result"]["isError"], true);
}

#[test]
fn the_picture_follows_the_dialog_in_the_action_report() {
    let mut engine = Engine::new(One {
        open_dialog: true,
        ..One::default()
    });
    let request = call(
        1,
        "act",
        json!({
            "app": "Notes", "window": "Notes", "steps": ["click b1"], "full": true, "see": true
        }),
    );
    let reply = crate::handle(&mut engine, &request.to_string()).unwrap();
    let content = &reply["result"]["content"];
    assert!(
        content[0]["text"]
            .as_str()
            .unwrap()
            .contains("Save changes?"),
        "{reply}"
    );
    assert_eq!(content[1]["type"], "image");
}

#[test]
fn an_implicit_dialog_returns_the_only_window_left_but_a_named_target_stays_scoped() {
    for named in [false, true] {
        let mut engine = Engine::new(One {
            close_dialog: true,
            ..One::default()
        });
        let mut args = json!({"app":"Notes","steps":["click b1"],"see":true});
        if named {
            args["window"] = json!("Save changes?");
        }
        let request = call(1, "act", args);
        let reply = crate::handle(&mut engine, &request.to_string()).unwrap();
        let content = &reply["result"]["content"];
        assert!(
            content[0]["text"]
                .as_str()
                .unwrap()
                .contains("still has window"),
            "{reply}"
        );
        assert_eq!(content[1]["type"] == "image", !named, "{reply}");
    }
}

#[test]
fn structured_edits_mix_with_commands_without_interpreting_data() {
    let mut engine = Engine::new(One {
        fields: vec![" Title ", "A1", "A10"],
        ..One::default()
    });
    let literal = "  a\n\"\\{title}\tclick b1  ";
    let reply = crate::tools::call(
        &mut engine,
        "act",
        &json!({"app": "Notes", "steps": [
            "click b1", {"field": "Title", "value": literal}, {"field": "A1", "value": "42"}
        ]}),
    );
    assert!(
        reply["content"][0]["text"]
            .as_str()
            .unwrap()
            .contains("3/3 steps"),
        "{reply}"
    );
    assert_eq!(
        *engine.platform().edits.borrow(),
        [(2, literal.to_owned()), (3, "42".into())]
    );
}

#[test]
fn malformed_edits_reject_the_entire_batch() {
    for invalid in [
        json!({"field":"A1","value":42}),
        json!({"field":" ","value":"42"}),
        json!({"field":"A1","value":"42","extra":true}),
        json!({"field":"A1"}),
    ] {
        let mut engine = Engine::new(One::default());
        let reply = crate::tools::call(
            &mut engine,
            "act",
            &json!({"app":"Notes","steps":["click b1",invalid]}),
        );
        assert_eq!(reply["isError"], true);
        assert!(!engine.platform().acted.get());
    }
}

#[test]
fn missing_or_ambiguous_fields_stop_before_the_next_command() {
    for name in ["A1", "Email", "Room"] {
        let mut engine = Engine::new(One {
            fields: vec!["A10", "Email address", "Room", " Room "],
            ..One::default()
        });
        let reply = crate::tools::call(
            &mut engine,
            "act",
            &json!({"app": "Notes", "steps": [
                {"field": name, "value": "bad"}, "click b1"
            ]}),
        );
        assert!(
            reply["content"][0]["text"]
                .as_str()
                .unwrap()
                .contains("stopped at step 1"),
            "{reply}"
        );
        assert!(!engine.platform().acted.get());
    }
}

#[test]
fn a_failed_field_edit_hides_the_value_in_its_caption_and_report() {
    let mut engine = Engine::new(One::default());
    let reply = crate::tools::call(
        &mut engine,
        "act",
        &json!({"app": "Notes","steps": [
            {"field":"Password","value":"private test input"}
        ]}),
    );
    let report = reply["content"][0]["text"].as_str().unwrap();
    assert!(
        report.contains("stopped at step 1 (`edit field`)"),
        "{report}"
    );
    assert!(!report.contains("private test input"));
}

#[test]
fn saved_edits_keep_exact_names_and_literal_braces() {
    let mut engine = Engine::new(One {
        fields: vec!["Title"],
        ..One::default()
    });
    let reply = crate::tools::call(
        &mut engine,
        "act",
        &json!({"app":"Notes","steps":[
            {"field":"Title","value":"{total}"}
        ]}),
    );
    assert_eq!(reply["isError"], false);
    let saved = engine.save().unwrap();
    let line = saved
        .lines()
        .find(|line| line.starts_with("set-exact "))
        .unwrap();
    let replay = hush_core::step::fill(line, &|_| Some("replacement".into()));
    assert_eq!(replay, hush_core::step::field_edit("Title", "{total}"));
    let mut other = Engine::new(One {
        fields: vec!["Title suffix"],
        ..One::default()
    });
    let report = other.act("Notes", None, &[replay]).unwrap();
    assert!(report.contains("stopped at step 1"), "{report}");
    assert!(!other.platform().acted.get());
}
