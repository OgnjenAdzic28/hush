"""Make a change the user spelled out, once a full read shows a single place for it."""

import asyncio

from .edits import CELL, clipped, elements, find, fits, result, same
from .wording import problem, title


async def scan(runner, job, edit, scope):
    """Each value the label could mean, and any allowed app that could not be read in full."""
    revision, found, unread = job.revision, [], None
    for app in ([scope] if scope else runner.apps):
        async with runner.hold(job, app):
            try:
                outline = await runner.read(runner.session(job), app)
            except ValueError as error:
                # An app that is not running cannot hold the value. Any other
                # failure could hide a second match.
                if "isn't running" not in str(error):
                    unread = app
                continue
        if job.revision != revision:
            break
        if clipped(outline):
            unread = app
        found += [(app, target, title(outline)) for target in find(edit, outline)]
    return found, unread


def named_field(target, edit, window):
    # A spreadsheet label refers to a neighbouring cell, and a text
    # selection needs its own steps. Only a field can be set by its label.
    return (0 < len(window) <= 60 and '"' not in window and "\\" not in window
            and not CELL.fullmatch(target.label)
            and target.steps == (f'set field "{target.label}" "{edit.value}"',))


async def change(runner, job, edit, scope=None):
    """Return the finished turn. None means the request needs a planner."""
    revision, session = job.revision, runner.session(job)
    deadline, wait = runner.deadline(), 0
    while True:
        await asyncio.sleep(wait)
        found, unread = await scan(runner, job, edit, scope)
        if job.revision != revision:
            return "paused", ""
        if unread and not runner.planner:
            raise ValueError(f"Couldn’t read all of {unread}, so nothing was changed.")
        if unread or len(found) != 1 or not fits(edit, found[0][1]):
            return None
        app, expected, window = found[0]
        async with runner.hold(job, app):
            before = await runner.read(session, app)
            if job.revision != revision:
                return "paused", ""
            if title(before) != window or find(edit, before) != [expected]:
                return None
            if same(expected.value, edit.value):
                return "done", f"{expected.label} is already {expected.value}."
            live = job.live
            if live and not live.final.done() and not await live.eligible(runner, job, app, expected, before):
                return None
            if job.revision != revision or (live and live.final.done() and not live.final.result()):
                return "stopped", "Request changed."
            native = not live and named_field(expected, edit, window)
            target = {"app": app}
            if native:
                target["window"] = window
                field = {"field": expected.label, "value": edit.value}
                receipt, wait = await runner.send(job, target, [field], deadline, native=True)
            else:
                receipt, wait = await runner.send(job, target, expected.steps, deadline)
            if receipt is None:
                continue  # Busy or just moved, so look everywhere again.
            if "# stopped at" in receipt or not receipt.startswith("# 1/1 steps" if native else "# "):
                raise ValueError(problem(receipt))
            job.acted = True
            job.steps += [{**target, "step": step} for step in expected.steps]
            if live:
                await live.settle(runner, job, app, expected, before)
                if not live.final.result():
                    return "stopped", "Request changed. Restored the original value."
            after = (await session.call("observe", **target, full=True, native=True) if native
                     else await runner.read(session, app))
        now = find(edit, after)
        if (native and title(after) != window) or len(now) != 1 or not same(now[0].value, edit.value):
            raise ValueError(f"{app} still doesn’t show {edit.value} for {expected.label}.")
        # Leave out the ref, which another session would not share.
        if native:
            rows = [m for m in elements(after) if m["role"] == "field" and m["name"] == expected.label]
            if len(rows) != 1 or rows[0]["clipped"]:
                raise ValueError(f"Couldn’t verify {expected.label} in {window}.")
            evidence = rows[0][0].strip().partition(" ")[2]
        else:
            evidence = next((line.strip().partition(" ")[2] for line in after.splitlines()
                             if now[0].value in line), now[0].value)
        job.proof = {**target, "done": f"{now[0].label} is now {now[0].value}.",
                     "evidence": evidence}
        return "done", result(edit, now[0], before, after)
