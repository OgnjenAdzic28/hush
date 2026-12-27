use super::*;

fn plan(engine: &mut Engine<Fake>, steps: &[&str]) -> Result<String> {
    engine.plan(
        "Editor",
        "Doc",
        &steps.iter().map(|s| s.to_string()).collect::<Vec<_>>(),
    )
}

#[test]
fn a_plan_reads_back_before_continuing_and_skips_satisfied_edits() {
    let mut engine = Engine::new(Fake::new());
    let edit = r#"set field "Name" "Ada {literal}""#;
    let report = plan(&mut engine, &[edit]).unwrap();
    assert!(
        report.starts_with("# 1/1 steps verified · 0 already"),
        "{report}"
    );
    assert!(report.contains("Ada {literal}"), "{report}");
    assert!(plan(&mut engine, &[edit]).unwrap().contains("1 already"));
    let report = plan(
        &mut engine,
        &[
            r#"set field "Name" "Ben" from "Ada {literal}""#,
            r#"click button "Save" expect sheet "Saved""#,
        ],
    )
    .unwrap();
    assert!(report.starts_with("# 2/2 steps verified"), "{report}");
    let world = engine.platform().world.borrow();
    assert_eq!(world.received, [7, 7, 7]);
    assert_eq!(world.name, "Ben");
    assert!(world.saved);
}

#[test]
fn a_field_beside_a_button_requires_the_right_value_and_never_presses_the_button() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().unnamed_field = true;
    let step = r#"set field right-of button "Save" "Alice" from """#;
    engine.platform().world.borrow_mut().secret_name = true;
    assert!(plan(&mut engine, &[step]).is_err());
    engine.platform().world.borrow_mut().secret_name = false;
    assert!(
        plan(
            &mut engine,
            &[r#"set field right-of button "Save" "Ada" from "old""#]
        )
        .is_err()
    );
    assert!(engine.platform().world.borrow().received.is_empty());
    let report = plan(&mut engine, &[step]).unwrap();
    assert!(report.contains("1/1 steps verified"), "{report}");
    let world = engine.platform().world.borrow();
    assert_eq!(world.name, "Alice");
    assert!(!world.saved);
    assert_eq!(world.received, [7]);
}

#[test]
fn an_ignored_edit_does_not_run_the_following_click() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().ignores_set = true;
    let err = plan(
        &mut engine,
        &[
            r#"set field "Name" "Ada""#,
            r#"click button "Save" expect sheet "Saved""#,
        ],
    )
    .unwrap_err()
    .to_string();
    assert!(err.contains("0/2") && err.contains("may have run"), "{err}");
    let world = engine.platform().world.borrow();
    assert_eq!(world.received, [7]);
    assert!(!world.saved);
}

#[test]
fn a_bad_tail_or_ambiguous_target_never_gets_an_action() {
    let mut engine = Engine::new(Fake::new());
    let edit = r#"set field "Name" "Ada""#;
    for steps in [
        vec![edit, "key enter"],
        vec![edit, edit],
        vec![edit; 9],
        vec![r#"set field "Na" "Ada""#],
        vec![r#"set field "Name" "Ada" from "Bob""#],
        vec![r#"click button "Save" expect field "Name""#],
    ] {
        assert!(plan(&mut engine, &steps).is_err(), "{steps:?}");
    }
    assert!(engine.plan("Edit", "Doc", &[edit.into()]).is_err());
    assert!(engine.plan("Editor", "Do", &[edit.into()]).is_err());
    engine.platform().world.borrow_mut().secret_name = true;
    assert!(plan(&mut engine, &[edit]).is_err());
    assert!(engine.platform().world.borrow().received.is_empty());
}

#[test]
fn a_plan_cannot_override_a_confirmation_or_follow_a_replaced_window() {
    let mut engine = Engine::new(Fake::new());
    let click = r#"click button "Save" expect sheet "Saved""#;
    engine.set_limits(hush_core::Limits::parse("confirm Editor: save").unwrap());
    assert!(
        plan(&mut engine, &[click])
            .unwrap_err()
            .to_string()
            .contains("asked before")
    );
    assert!(engine.platform().world.borrow().received.is_empty());
    engine.set_limits(hush_core::Limits::default());
    {
        let mut world = engine.platform().world.borrow_mut();
        world.closes_on_save = true;
        world.reopens = true;
    }
    assert!(plan(&mut engine, &[click, r#"set field "Name" "Ada""#]).is_err());
    assert_eq!(engine.platform().world.borrow().received, [7]);
}

#[test]
fn only_a_predicted_title_change_on_the_same_window_is_a_checkpoint() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().retitles_on_save = true;
    let click = r#"click button "Save" expect window "Saved""#;
    assert!(plan(&mut engine, &[click]).is_ok());
    let mut engine = Engine::new(Fake::new());
    {
        let mut world = engine.platform().world.borrow_mut();
        world.retitles_on_save = true;
        world.closes_on_save = true;
        world.reopens = true;
    }
    assert!(plan(&mut engine, &[click]).is_err());
}

#[test]
fn a_later_action_cannot_silently_undo_an_earlier_edit() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().reset_on_save = true;
    let error = plan(
        &mut engine,
        &[
            r#"set field "Name" "Ada""#,
            r#"click button "Save" expect sheet "Saved""#,
        ],
    )
    .unwrap_err()
    .to_string();
    assert!(error.contains("final check of step 1"), "{error}");
    assert_eq!(engine.platform().world.borrow().received, [7, 7]);
}

#[test]
fn a_temporary_title_after_an_edit_never_repeats_the_input() {
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().busy_titles_after_edit = 2;
    let report = plan(
        &mut engine,
        &[
            r#"set field "Name" "Ada""#,
            r#"click button "Save" expect sheet "Saved""#,
        ],
    )
    .unwrap();
    assert!(report.starts_with("# 2/2 steps verified"));
    assert_eq!(engine.platform().world.borrow().received, [7, 7]);
}

#[test]
fn a_new_call_must_observe_the_replacement_even_if_its_title_matches() {
    let mut engine = Engine::new(Fake::new());
    let edit = r#"set field "Name" "Ada""#;
    plan(&mut engine, &[edit]).unwrap();
    {
        let mut world = engine.platform().world.borrow_mut();
        world.closed = true;
        world.reopens = true;
        world.name.clear();
    }
    assert!(
        plan(&mut engine, &[edit])
            .unwrap_err()
            .to_string()
            .contains("observe again")
    );
    assert_eq!(engine.platform().world.borrow().received, [7]);
    engine
        .observe_native("Editor", ObserveOptions::default())
        .unwrap();
    plan(&mut engine, &[edit]).unwrap();
    assert_eq!(engine.platform().world.borrow().received, [7, 9]);
}

#[test]
fn a_view_can_rename_its_window_only_if_the_same_selector_is_now_selected() {
    for replace in [false, true] {
        let mut engine = Engine::new(Fake::new());
        {
            let mut world = engine.platform().world.borrow_mut();
            world.view_selector = Some(Role::Tab);
            world.replace_selector = replace;
        }
        let result = plan(&mut engine, &[r#"select tab "Overview""#]);
        assert_eq!(result.is_ok(), !replace, "{result:?}");
        if let Ok(view) = result {
            assert!(view.contains(r#"window "Summary""#), "{view}");
        }
        assert_eq!(engine.platform().world.borrow().received, [7]);
    }
}

#[test]
fn a_checked_row_still_needs_selection_and_selected_state_before_advancing() {
    let select = r#"select row "Overview""#;
    for ignored in [false, true] {
        let mut engine = Engine::new(Fake::new());
        {
            let mut world = engine.platform().world.borrow_mut();
            world.view_selector = Some(Role::Row);
            world.ignores_set = ignored;
        }
        let result = plan(&mut engine, &[select, select]);
        let world = engine.platform().world.borrow();
        assert_eq!(world.ops, ["Select(Save)"]);
        if ignored {
            assert!(result.unwrap_err().to_string().contains("expected state"));
        } else {
            assert!(
                result
                    .unwrap()
                    .starts_with("# 2/2 steps verified · 1 already")
            );
        }
    }
}

#[test]
fn row_selection_respects_confirmation_and_window_identity() {
    let select = r#"select row "Overview""#;
    let mut engine = Engine::new(Fake::new());
    engine.platform().world.borrow_mut().view_selector = Some(Role::Row);
    engine.set_limits(hush_core::Limits::parse("confirm Editor: overview").unwrap());
    assert!(
        plan(&mut engine, &[select])
            .unwrap_err()
            .to_string()
            .contains("asked before")
    );
    assert!(engine.platform().world.borrow().ops.is_empty());
    engine.set_limits(hush_core::Limits::default());
    engine.platform().world.borrow_mut().replace_selector = true;
    assert!(
        plan(&mut engine, &[select, select])
            .unwrap_err()
            .to_string()
            .contains("view selector changed")
    );
    assert_eq!(engine.platform().world.borrow().ops, ["Select(Save)"]);
}

#[test]
fn a_sidebar_row_named_by_its_cell_text_can_be_selected_and_checked() {
    let mut engine = Engine::new(Fake::new());
    {
        let mut world = engine.platform().world.borrow_mut();
        world.view_selector = Some(Role::Row);
        world.label_in_cell = true;
    }
    let step = r#"select row "Overview""#;
    let result = plan(&mut engine, &[step, step]).unwrap();
    assert!(result.starts_with("# 2/2 steps verified · 1 already"));
    assert_eq!(engine.platform().world.borrow().ops, ["Select(Save)"]);
}

#[test]
fn confirmation_applies_to_a_sidebar_row_named_by_its_cell_text() {
    let mut engine = Engine::new(Fake::new());
    {
        let mut world = engine.platform().world.borrow_mut();
        world.view_selector = Some(Role::Row);
        world.label_in_cell = true;
    }
    engine.set_limits(hush_core::Limits::parse("confirm Editor: overview").unwrap());
    let result = plan(&mut engine, &[r#"select row "Overview""#]).unwrap_err();
    assert!(result.to_string().contains("asked before"), "{result}");
    assert!(engine.platform().world.borrow().ops.is_empty());
}
