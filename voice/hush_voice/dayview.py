"""Navigate a native day view without reading appointment details into the planner."""

import asyncio
import re
from datetime import date, datetime, timedelta

from .permissions import unique_button
from .wording import title


def requested_day(words, today):
    match = re.fullmatch(
        r"(?:go to|show me|show|take me to) "
        r"(?:(?:what(?:'s|’s| is) (?:on|coming up)|what I(?:'ve|’ve| have) got(?: coming up)?|"
        r"my (?:schedule|meetings|appointments))(?: on| for)? )?"
        r"(today|tomorrow|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)", words, re.I)
    if not match:
        return None
    name = match[1].lower()
    if name in ("today", "tomorrow"):
        return today + timedelta(days=int(name == "tomorrow"))
    return next(today + timedelta(days=i) for i in range(7)
                if (today + timedelta(days=i)).strftime("%A").lower() == name)


def shown(outline):
    dates = re.findall(r'^ *e\d+ group "Day Calendar Area" = "([^"]+)"', outline, re.M)
    if len(dates) == 1 and title(outline) and " also has window " not in outline:
        try:
            return datetime.strptime(dates[0], "%B %d, %Y").date()
        except ValueError:
            pass
    return None


async def navigate(runner, job, app, day):
    revision, session = job.revision, runner.session(job)
    target = {"app": app}
    async with runner.hold(job, app):
        screen = await runner.read(session, app)
        deadline, wait, moves = runner.deadline(), 0, 0
        while moves < 8:
            current = shown(screen)
            if revision != job.revision or not current:
                break
            if current == day:
                note = day.strftime("%A, %B %-d")
                job.proof = {**target, "done": note, "evidence": day.strftime("%B %-d, %Y")}
                return "done", note
            delta = (day - current).days
            label = "Today" if abs(delta) > 6 else "next day" if delta > 0 else "previous day"
            if not unique_button(screen, label):
                break
            step = f'click button "{label}"'
            receipt, wait = await runner.send(job, target, [step], deadline, native=True)
            if receipt is None:
                if wait:
                    await asyncio.sleep(wait)
                screen = await runner.read(session, app)
                if shown(screen) != current:
                    break
                continue
            moves += 1
            if not receipt or not receipt.startswith("# 1/1 steps"):
                break
            job.acted = True
            job.steps.append({**target, "step": step})
            screen = await runner.read(session, app)
            expected = date.today() if label == "Today" else current + timedelta(days=1 if delta > 0 else -1)
            if shown(screen) != expected:
                break
    return "paused", f"I couldn’t verify the date. Check Day view in {app}."
