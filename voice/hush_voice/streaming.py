"""Only a repeated numeric instruction followed by an independent clause can start early."""

import asyncio
import re

from .edits import edit_request, elements, find, grid_values, same
from .wording import title


def candidate(text):
    parts = re.split(r",?\s+and also\b", text, maxsplit=1, flags=re.I)
    edit = edit_request(parts[0])
    if not edit or not re.fullmatch(r"\d{1,9}(?:\.\d+)?", edit.value):
        return None, False
    return edit, len(parts) == 2


class LiveEdit:
    def __init__(self, edit):
        self.edit = edit
        self.final = asyncio.get_running_loop().create_future()

    def resolve(self, keep):
        if not self.final.done():
            self.final.set_result(keep)

    async def accepted(self):
        if not self.final.done():
            done, _ = await asyncio.wait([self.final], timeout=20)
            if not done:
                self.resolve(False)
        return self.final.result()

    async def eligible(self, runner, job, app, target, before):
        # Check the formula bar as well as the displayed number. A formula
        # cannot be restored by putting its result back.
        if (app not in {"LibreOffice", "Numbers", "Microsoft Excel"} or not title(before)
                or " also has window " in before or not re.fullmatch(r"\d{1,9}(?:\.\d+)?", target.value)):
            return False
        for label, address, value in grid_values(before):
            if (label.rstrip(" :") != target.label or value != target.value or
                    target.steps != (f'set field "{address}" "{self.edit.value}"',)):
                continue
            if literal(before, address, value):
                return True
            session = runner.session(job)
            receipt = await session.call("act", app=app, steps=[f'focus field "{address}"'])
            if not receipt.startswith("# 1/1 steps"):
                return False
            current = await runner.read(session, app)
            return (title(current) == title(before) and " also has window " not in current
                    and find(self.edit, current) == [target] and literal(current, address, value))
        return False

    async def settle(self, runner, job, app, target, before):
        """Keep the app lock until the final. A correction must not overwrite a later edit."""
        if await self.accepted():
            return
        session = runner.session(job)
        current = await runner.read(session, app)
        matches = find(self.edit, current)
        if (title(current) == title(before) and " also has window " not in current
                and len(matches) == 1 and matches[0].steps == target.steps
                and same(matches[0].value, self.edit.value)):
            if not await self.eligible(runner, job, app, matches[0], current):
                raise ValueError(f"Check {target.label}. The cell changed.")
            undo = target.steps[0].rsplit(' "', 1)[0] + f' "{target.value}"'
            receipt = await session.call("act", app=app, steps=[undo])
            if receipt.startswith("# 1/1 steps") and "# stopped" not in receipt:
                after = await runner.read(session, app)
                if title(after) == title(before) and find(self.edit, after) == [target]:
                    return
        raise ValueError(f"Check {target.label} in {app}. I couldn’t restore the earlier value.")


def literal(outline, address, value):
    fields = list(elements(outline))
    return (any(m["role"] == "textarea" and m["name"] == address and m["value"] == address for m in fields)
            and [m["value"] for m in fields if m["role"] == "textarea" and not m["name"]] == [value])
