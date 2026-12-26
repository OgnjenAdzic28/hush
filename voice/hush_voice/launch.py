"""Start the named app while listening. Only the finished request can spend that head start."""

import asyncio
import re
from dataclasses import dataclass

from .edits import edit_request
from .wording import title


@dataclass(frozen=True)
class Launch:
    app: str
    rest: str


def launch(text, apps):
    """Match complete names only. "Open Music Box" must not open Music."""
    prefix = re.match(
        r"^(?:hey[, ]+)?(?:(?:can|could|would|will) you )?(?:please )?"
        r"(?:open(?: up)?|launch|go to|pull up|bring up|switch to|head over to|let me see|show me) "
        r"(?:(?:my|the) )?", text, re.I)
    if not prefix:
        return None
    words = text[prefix.end():].strip(" .,!?…")
    matches = []
    for app in apps:
        # Speech recognition often adds a space in names like TextEdit.
        name = r" *".join(re.escape(part) for part in re.sub(r"(?<=[a-z])(?=[A-Z])", " ", app).split())
        if not name:
            continue
        m = re.fullmatch(name + r"(?:,? (?:and(?: then)?|then)(?: (.+))?| for me)?", words, re.I)
        if not m:
            # “Pull up the meeting notes in TextEdit and tell me …”
            m = re.fullmatch(r"[\w -]{1,64} in " + name + r",? and ((?:tell me|check|read|summari[sz]e) .+)",
                             words, re.I)
        if m:
            matches.append(Launch(app, m[1] or ""))
    return matches[0] if len(matches) == 1 else None


class Opening:
    """One speculative launch per utterance, cancellable while waiting for the app lock."""

    def __init__(self, runner):
        self.runner = runner
        self.previous = self.app = self.task = None
        self.tasks = set()

    def partial(self, text):
        request = launch(text, self.runner.apps)
        app = request.app if request else None
        if self.task:
            if self.app != app and not self.task.done():
                self.task.cancel()
        elif app and (request.rest or self.previous == app):
            self.app = app
            self.task = asyncio.create_task(self.open(app))
            self.tasks.add(self.task)
            self.task.add_done_callback(self.tasks.discard)
        self.previous = app

    async def open(self, app):
        async with self.runner.lock(app):
            session = self.runner.factory(0)
            try:
                # Even focusing an existing control could redirect the user's typing.
                await session.call("observe", app=app, full=True)
            except (OSError, ValueError, TimeoutError):
                pass  # The final request reads again and reports any real failure.
            finally:
                await session.close()

    def finish(self, text=""):
        request = launch(text, self.runner.apps) if text else None
        if self.task and (not request or request.app != self.app):
            self.task.cancel()
        self.app = self.previous = self.task = None

    async def close(self):
        self.finish()
        if self.tasks:
            await asyncio.gather(*self.tasks, return_exceptions=True)


def named_edit(opening):
    """Keep the stated old value as a precondition on requests to move a named entry."""
    words = re.sub(r"^(?:let's |let’s )", "", opening.rest, flags=re.I)
    if re.search(r"\b(?:in|on|into|using|inside|within|via|over to|at|for)\b", words, re.I):
        return None
    if edit := edit_request(words):
        return edit
    moved = re.sub(r"^((?:(?:can|could|would) you )?(?:please )?)move ", r"\1change ", words, flags=re.I)
    if moved != words:
        edit = edit_request(moved)
        if edit and edit.old:
            return edit
    return None


def search_field(outline):
    refs = re.findall(r'^ *([a-z]\d+) search(?: "[^"\\]*")?(?: = "(?:[^"\\]|\\.)*")? *$', outline, re.M)
    if len(refs) == 1 and " also has window " not in outline and " sheet " not in outline and title(outline):
        return refs[0]
    return None


async def search(runner, job, request, screen):
    match = re.fullmatch(r"(?:look up|search for|find) ([\w '-]{1,100})", request.rest, re.I)
    ref = search_field(screen)
    if not match or not ref or re.search(r"\b(and|then|unless|if|except|actually|but)\b", match[1], re.I):
        return None
    app, query = request.app, match[1]
    revision, session = job.revision, runner.session(job)
    deadline, wait = runner.deadline(), 0
    async with runner.hold(job, app):
        step = f'set {ref} "{query}"'
        while True:
            if wait:
                await asyncio.sleep(wait)
            before = await runner.read(session, app)
            if revision != job.revision or search_field(before) != ref or title(before) != title(screen):
                return "paused", "The search box changed. Repeat the request."
            receipt, wait = await runner.send(job, {"app": app}, [step], deadline)
            if receipt is not None:
                break
        if not receipt or not receipt.startswith("# 1/1 steps"):
            return "paused", f"I couldn’t enter the search in {app}."
        job.acted = True
        job.steps.append({"app": app, "step": step})
        after = await runner.read(session, app)
    if not re.search(rf'^ *{ref} search(?: "[^"]*")? = "{re.escape(query)}"', after, re.M):
        return "paused", f"Check the search in {app}."
    note = f"Entered “{query}” in {app}."
    job.proof = {"app": app, "done": note, "evidence": query}
    return "done", note
