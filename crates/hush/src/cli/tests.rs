use super::*;

fn strings(args: &[&str]) -> Vec<String> {
    args.iter().map(|a| a.to_string()).collect()
}

#[test]
fn a_native_call_cannot_run_as_an_ordinary_call_on_an_old_host() {
    for args in [
        strings(&["observe", "42", "--native", "--window", "", "--full"]),
        strings(&["act", "42", "--native", "click button \"Details\""]),
    ] {
        let wire = prepare(&args, std::io::empty()).unwrap();
        assert_eq!(wire[0], format!("native-{}", args[0]));
        assert_eq!(wire[1..], args[1..]);
        assert!(Flags::parse(&wire[1..]).native(&args[0]).unwrap());
    }
    for args in [
        strings(&["observe", "42", "--native", "--menus"]),
        strings(&["observe", "42", "--native", "--window"]),
        strings(&[
            "observe", "42", "--native", "--window", "X", "--window", "Y",
        ]),
        strings(&["act", "42", "--native", "click b1", "click b2"]),
        strings(&["act", "42", "--window", "--native", "click b1"]),
    ] {
        assert!(prepare(&args, std::io::empty()).is_err());
    }
    let pass = strings(&["open", "Editor", "--", "--native"]);
    assert_eq!(prepare(&pass, std::io::empty()).unwrap(), pass);
}

#[test]
fn timeline_events_come_from_stdin_with_a_dash() {
    let input = "0 tap a\n100 tap b\n".as_bytes();
    assert_eq!(
        prepare(
            &strings(&["timeline", "Piano", "--window", "W", "-"]),
            input
        )
        .unwrap(),
        strings(&["timeline", "Piano", "--window", "W", "0 tap a", "100 tap b"])
    );
    let untouched = strings(&["act", "Notes", "-"]);
    assert_eq!(prepare(&untouched, "x".as_bytes()).unwrap(), untouched);
}

#[test]
fn test_paths_and_the_results_folder_are_made_absolute() {
    let cwd = Path::new("/work");
    assert_eq!(
        with_absolute_out(&strings(&["test", "a.hush", "--record", "/abs/b"]), cwd),
        strings(&[
            "test",
            "/work/a.hush",
            "--record",
            "/abs/b",
            "--out",
            "/work/hush-results"
        ])
    );
    assert_eq!(
        with_absolute_out(&strings(&["test", "tests", "--out", "out"]), cwd),
        strings(&["test", "/work/tests", "--out", "/work/out"])
    );
    assert_eq!(
        with_absolute_out(
            &strings(&["test", "t", "--repeat", "3", "--report", "--out", "o"]),
            cwd
        ),
        strings(&[
            "test", "/work/t", "--repeat", "3", "--report", "--out", "/work/o"
        ])
    );
}

#[test]
fn see_output_is_made_absolute() {
    let cwd = Path::new("/work");
    assert_eq!(
        with_absolute_out(&strings(&["see", "Notes", "--out", "a.jpg"]), cwd),
        strings(&["see", "Notes", "--out", "/work/a.jpg"])
    );
    assert_eq!(
        with_absolute_out(&strings(&["see", "Notes", "--out", "/tmp/a.jpg"]), cwd),
        strings(&["see", "Notes", "--out", "/tmp/a.jpg"])
    );
    assert_eq!(
        with_absolute_out(&strings(&["see", "Notes"]), cwd),
        strings(&["see", "Notes", "--out", "/work/hush-see.jpg"])
    );
    assert_eq!(
        with_absolute_out(&strings(&["view", "Notes"]), cwd),
        strings(&["view", "Notes", "--out", "/work/hush-view.html"])
    );
    assert_eq!(
        with_absolute_out(&strings(&["act", "Notes", "--out"]), cwd),
        strings(&["act", "Notes", "--out"])
    );
}

#[test]
fn controls_only_writes_to_the_callers_explicit_path() {
    let cwd = Path::new("/work");
    let args = strings(&["controls", "Notes"]);
    assert_eq!(with_absolute_out(&args, cwd), args);
    assert_eq!(
        with_absolute_out(&strings(&["controls", "Notes", "--out", "a.json"]), cwd),
        strings(&["controls", "Notes", "--out", "/work/a.json"])
    );
}

#[test]
fn json_view_keeps_the_callers_path_and_never_defaults_to_html() {
    let cwd = Path::new("/work");
    let args = strings(&["view", "--json", "Notes"]);
    assert_eq!(with_absolute_out(&args, cwd), args);
    assert_eq!(Flags::parse(&args[1..]).app().unwrap(), "Notes");
    assert_eq!(
        with_absolute_out(
            &strings(&["view", "Notes", "--json", "--out", "a.json"]),
            cwd
        ),
        strings(&["view", "Notes", "--json", "--out", "/work/a.json"])
    );
}

#[test]
fn open_takes_environment_and_arguments_after_the_double_dash() {
    let (app, parsed) = opening(&strings(&[
        "/Apps/Lab.app",
        "--new",
        "--env",
        "HOME=/tmp/h",
        "--",
        "--flag",
        "file.ods",
    ]))
    .unwrap();
    assert_eq!(app, "/Apps/Lab.app");
    assert!(parsed.new_instance);
    assert_eq!(parsed.env, vec![("HOME".into(), "/tmp/h".into())]);
    assert_eq!(parsed.args, strings(&["--flag", "file.ods"]));
    assert!(opening(&strings(&["Lab", "extra"])).is_err());
    assert!(opening(&strings(&["Lab", "--env", "NOEQUALS"])).is_err());
}
