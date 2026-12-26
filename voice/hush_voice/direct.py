"""Make a change the user spelled out, once a full read shows a single place for it."""

import asyncio

from .edits import clipped, find, fits, result, same
from .wording import problem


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
        found += [(app, target) for target in find(edit, outline)]
    return found, unread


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
        app, expected = found[0]
        async with runner.hold(job, app):
            before = await runner.read(session, app)
            if job.revision != revision:
                return "paused", ""
            if find(edit, before) != [expected]:
                return None
            if same(expected.value, edit.value):
                return "done", f"{expected.label} is already {expected.value}."
            live = job.live
            if live and not live.final.done() and not await live.eligible(runner, job, app, expected, before):
                return None
            if job.revision != revision or (live and live.final.done() and not live.final.result()):
                return "stopped", "Request changed."
            receipt, wait = await runner.send(job, {"app": app}, expected.steps, deadline)
            if receipt is None:
                continue  # Busy or just moved, so look everywhere again.
            if "# stopped at" in receipt or not receipt.startswith("# "):
                raise ValueError(problem(receipt))
            job.acted = True
            job.steps += [{"app": app, "step": step} for step in expected.steps]
            if live:
                await live.settle(runner, job, app, expected, before)
                if not live.final.result():
                    return "stopped", "Request changed. Restored the original value."
            after = await runner.read(session, app)
        now = find(edit, after)
        if len(now) != 1 or not same(now[0].value, edit.value):
            raise ValueError(f"{app} still doesn’t show {edit.value} for {expected.label}.")
        # Leave out the ref, which another session would not share.
        evidence = next((line.strip().partition(" ")[2] for line in after.splitlines()
                         if now[0].value in line), now[0].value)
        job.proof = {"app": app, "done": f"{now[0].label} is now {now[0].value}.",
                     "evidence": evidence}
        return "done", result(edit, now[0], before, after)
