"""Replace one spoken literal in the current VS Code editor, never a terminal or chat."""

import json
import re

from .edits import elements
from .liveplan import background
from .wording import title

APP = "Visual Studio Code"


def document(screen):
    name = title(screen)
    if (not name or " also has window " in screen or " sheet " in screen
            or not re.fullmatch(r"[\w.-]+\.(?:js|ts|json|jsx|tsx|py|toml|yaml|yml)", name)):
        return None
    fields = [f for f in elements(screen) if f["role"] == "textarea" and f["name"] == name]
    if len(fields) != 1 or fields[0]["clipped"] or not fields[0]["value"]:
        return None
    try:
        return fields[0]["ref"], json.loads('"' + fields[0]["value"] + '"')
    except ValueError:
        return None


def literal(edit, text):
    if not edit.old or not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", edit.label):
        return None
    key = rf"""^ *["']?{re.escape(edit.label)}["']? *[:=] *"""
    if len(re.findall(key, text, re.I | re.M)) != 1:
        return None
    m = re.search(key + r"""(["']?)([\w-]+)\1 *[,;]? *$""", text, re.I | re.M)
    if not m or m[2].casefold() != edit.old.casefold() or text.casefold().count(edit.old.casefold()) != 1:
        return None
    pattern = r"[a-zA-Z][a-zA-Z0-9_-]{0,39}" if m[1] else r"(?:0|[1-9][0-9]{0,8})"
    if not all(re.fullmatch(pattern, x) for x in (edit.old, edit.value)):
        return None
    value = edit.value.lower() if m[2].islower() else edit.value
    return m[2], value, text[:m.start(2)] + value + text[m.end(2):]


async def replace(runner, job, edit):
    session, revision = runner.session(job), job.revision
    async with runner.hold(job, APP):
        screen = await runner.read(session, APP)
        doc = document(screen)
        if not doc or f" · focus {doc[0]}\n" not in screen:
            return None
        change = literal(edit, doc[1])
        if not change:
            return None
        old, value, expected = change
        target = {"app": APP, "window": title(screen)}
        pause = "paused", "Check the selection in the editor. I couldn’t verify the replacement."

        async def act(*steps):
            if not background(await session.call("apps", query=APP), APP) or revision != job.revision:
                return False
            receipt = await session.call("act", **target, steps=list(steps))
            return receipt.startswith(f"# {len(steps)}/{len(steps)} steps") and "# stopped" not in receipt

        if not await act("key cmd+f"):
            return pause
        find = await runner.read(session, APP)
        field = re.search(r'^ *(t\d+) textarea "Find(?:, [^"]+)?" = ', find, re.M)
        if (title(find) != title(screen) or document(find) != doc or not field
                or f" · focus {field[1]}\n" not in find
                or not re.search(r'checkbox "Use Regular Expression[^"]*" = off', find)):
            return pause
        if not await act("key cmd+a", f'type "{old}"', "key enter", "key escape"):
            return pause
        selected = await runner.read(session, APP)
        # VS Code dismisses a notification before Find on the first Escape.
        if (document(selected) == doc and title(selected) == target["window"]
                and f" · focus {field[1]}\n" in selected
                and f"1 of 1 found for '{old}'" in selected):
            if not await act("key escape"):
                return pause
            selected = await runner.read(session, APP)
        # The accessible editor may only show part of a file. Find must also
        # confirm uniqueness across the entire document.
        if (title(selected) != title(screen) or document(selected) != doc
                or f" · focus {doc[0]}\n" not in selected or f"({len(old)} selected)" not in selected
                or f"1 of 1 found for '{old}'" not in selected):
            return pause
        if not await act(f'type "{value}"'):
            return pause
        job.acted = True
        # Replaying a bare type step would bypass Find and its uniqueness check.
        job.steps.clear()
        after = await runner.read(session, APP)
        if title(after) != title(screen) or document(after) != (doc[0], expected):
            return pause
        note = f"Set {edit.label} to {value} in {title(screen)}."
        job.proof = {**target, "done": note, "evidence": value}
        return "done", note
