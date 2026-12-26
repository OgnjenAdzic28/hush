"""Time the first app callback and panel completion, independent of tool output."""

import json
import time


def exercise(pid, folder, root, run, state, wait_for, switch_test):
    def read():
        return state(folder)

    def act(*steps):
        result = run("act", pid, "--window", "First target", *steps)
        print(result.splitlines()[0], flush=True)
        if "# stopped at" in result:
            raise RuntimeError(result[:500])
        return result

    before = read()
    first = []
    if switch_test:
        run("observe", pid, "--window", "First target")
        (folder / "begin-switch").touch()
        wait_for(lambda: read()["active"] == int(pid))
        print("Fixture in front, starting batch", flush=True)
        first = ["click Increment", 'wait text "Background" within 5s']

    source = folder / "Folder/Input file.txt"
    export = folder / "Export file.txt"
    start = time.time()
    act(*first, 'click button "Attach"', f'choose-file "{source}"')
    wait_for(lambda: read()["opened"] == 1)
    if switch_test and read()["handoffs"] != 1:
        raise RuntimeError("No foreground to background handoff during the batch")
    act('click button "Export"', f'save-file "{export}"')
    wait_for(lambda: read()["saved"] == 1)
    if export.read_text() != "export":
        raise RuntimeError("Wrong export content")
    events = json.loads((folder / "events.json").read_text())
    if len(events) != 4:
        raise RuntimeError("Expected two panel opens and two completions")
    print(json.dumps({
        "request_to_attach_ms": round((events[0] - start) * 1000),
        "callback_gaps_ms": [round((b - a) * 1000) for a, b in zip(events, events[1:])],
    }), flush=True)

    workflow = root / "form.hush"
    workflow.write_text(
        f'app {pid}\nwindow "First target"\n'
        'if-present button "Dismiss" then click button "Dismiss"\n'
        'set field "Name" "@{title}"\nexpect field "Name" = "@{title}"\n'
    )
    if "form.hush title" not in run("workflows", root):
        raise RuntimeError("Workflow not listed")
    for n in (421, 422):
        print(run("run", workflow, f"title=bench-{n}").strip(), flush=True)
        wait_for(lambda: read()["name"] == n)
    result = run("act", pid, "--window", "First target", 'click button "Export"', f'save-file "{export}"')
    if "won't replace" not in result or export.read_text() != "export":
        raise RuntimeError("Expected overwrite refusal")
    act('click button "Cancel"')
    after = read()
    keys = ("front", "clipboard", "pointer", "switch", "wrong", "handoffs")
    delta = {key: after[key] - before[key] for key in keys}
    print(json.dumps(delta), flush=True)
    if delta["wrong"] or delta["clipboard"] or delta["pointer"]:
        raise RuntimeError("Wrong document, clipboard change or pointer movement")
    expected = 2 if switch_test else 0
    if delta["switch"] != expected or after["active"] != before["active"]:
        raise RuntimeError("Unexpected foreground change")
