"""Independent jobs. Only the owner of a turn can commit its result."""

import asyncio
import re
from contextlib import nullcontext
from dataclasses import dataclass, field

from .conversation import Answer, FollowUps
from .dialogue import question
from .buttons import button_request
from .edits import edit_request
from .wording import problem
from .launch import Opening, launch
from .liveplan import Draft, LivePlan, instruction
from .plans import Plan
from .streaming import LiveEdit, candidate

NUMBER = dict(
    zip(
        ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"],
        range(1, 11),
    )
)
TERMINAL = {"done", "failed", "stopped"}


@dataclass
class Job:
    id: int
    goal: str
    state: str = "queued"
    note: str = ""
    revision: int = 0
    history: list = field(default_factory=list)
    pending: dict | None = None
    approved: bool = False
    confirmation: bool = False
    task: asyncio.Task | None = None
    acted: bool = False
    provisional: bool = False
    standalone: bool = False
    live: LiveEdit | None = None
    dispatching: bool = False
    withdrawn: bool = False
    steps: list = field(default_factory=list)
    proof: dict | None = None
    workflow: list | None = None
    checked: Plan | None = None
    refresh: bool = True
    previous_question: str | None = None
    conversational: bool = False
    source_app: str | None = None
    draft: Draft | None = None
    # When Hush asked the question in the note, if the note is one.
    asked: float | None = None
    # The last target and its outline, and the window and words on the review card.
    seen: tuple = (None, "")
    card: tuple = ("", "")

    def describe(self):
        # The app, window and exact step let a client show what an approval will run.
        proposal = self.pending if self.state == "review" else None
        return {
            **({"app": proposal["app"], "window": self.card[0], "step": proposal["step"]}
               if proposal else {}),
            "id": self.id,
            "goal": self.goal,
            "state": self.state,
            "note": self.note,
            "steps": len(self.steps),
            "verified": self.proof is not None,
            # The note is for people. A client can check the words that proved it.
            **({"evidence": self.proof["evidence"][:100]} if self.proof else {}),
        }


def classify(text):
    clean = text.strip().rstrip(".?!").strip()
    clean = re.sub(
        r"^(stop|pause|change|cancel|resume|approve)[,:.]\s*",
        r"\1 ",
        clean,
        flags=re.IGNORECASE,
    )
    if not clean:
        raise ValueError("Say a task or ask for status.")
    if re.fullmatch(
        r"(?:status|list tasks|what (?:have you finished|are you doing)(?: so far)?)",
        clean,
        re.IGNORECASE,
    ):
        return "status", None, ""
    if re.fullmatch(
        r"(?:stop|pause|change|cancel|resume|approve) (?:it|that|this|that one|this one|the other one|the first one)",
        clean,
        re.IGNORECASE,
    ):
        raise ValueError("Which task? Say the task number.")
    cmd = re.fullmatch(
        r"(stop|cancel|pause|resume|change|approve)\s+(?:task[,:.]?\s+)?(\w+)[,:.]?\s*(.*)",
        clean,
        re.IGNORECASE,
    )
    if cmd and (cmd[2].isdecimal() or cmd[2].lower() in (*NUMBER, "all", "everything")):
        verb, target, rest = cmd.groups()
        verb = {"cancel": "stop"}.get(verb.lower(), verb.lower())
        target = target.lower()
        if (
            target in ("all", "everything")
            and verb in ("pause", "resume", "stop")
            and not rest
        ):
            return verb, "all", ""
        number = int(target) if target.isdecimal() else NUMBER.get(target)
        if not number or (verb == "change") != bool(rest):
            raise ValueError(
                "Name a task number, for example ‘change task two, use December’."
            )
        return verb, number, rest
    if re.match(
        r"^(?:actually|instead|(?:stop|cancel|pause|resume|approve)(?: task|$)|change task|update task)\b",
        clean,
        re.IGNORECASE,
    ):
        raise ValueError(
            "Which task? Say ‘change task two’ followed by the correction."
        )
    return "new", None, text.strip()


def split_goals(text):
    # Don't split on an ordinary “and”, which frequently describes dependent work.
    items = re.split(
        r"\s*;\s*|[.!?,]\s+(?:and\s+)?also[, ]+|\s+and also\s+|\s+in parallel[, ]+",
        re.sub(r"^also[, ]+", "", text, flags=re.IGNORECASE),
        flags=re.IGNORECASE,
    )
    goals = [g.strip() for g in items if g.strip()]
    if not goals or len(goals) > 8:
        raise ValueError("Give between one and eight tasks at a time.")
    return goals


class Board:
    def __init__(self, runner, emit, workers=3):
        if not 1 <= workers <= 8:
            raise ValueError("Choose 1 to 8 workers.")
        self.runner, self.emit = runner, emit
        self.slots = asyncio.Semaphore(workers)
        self.jobs = {}
        self.serial = 0
        self.dialogue = asyncio.Lock()
        self.follow_ups = FollowUps()
        self.preview: tuple[str, Job] | None = None
        self.warming: asyncio.Task | None = None
        self.last_edit = self.early = None
        self.opening = Opening(runner)
        self.live_plan = LivePlan(runner, emit)

    def prepare(self, agent=None):
        """Get ready while the user is still speaking. Never starts or changes a task."""
        if self.warming and not self.warming.done():
            return

        async def warm():
            await asyncio.gather(
                *([self.runner.prepare()] if self.runner.edits or self.runner.context else []),
                *([agent.prepare()] if agent else []), return_exceptions=True,
            )

        self.warming = asyncio.create_task(warm())

    def preview_button(self, text):
        """Only the single-app, local, manually reviewed button path may start early."""
        if self.preview:
            _, job = self.preview
            if job.revision == 0 and not (job.acted or job.dispatching):
                job.withdrawn = True
                if job.state not in TERMINAL | {"stopping"}:
                    self.submit(f"stop {job.id}")
                if not job.task:
                    self.jobs.pop(job.id, None)
            self.preview = None
            self.status()
        if not text or not self.runner.buttons or not button_request(text):
            return
        if split_goals(text) != [text]:
            return
        self.submit(text, provisional=True)

    def partial(self, text):
        if not self.runner.automatic:
            return
        self.opening.partial(text)
        if not self.follow_ups.pending and all(j.state in TERMINAL for j in self.jobs.values()):
            self.live_plan.partial(text)
        else:
            self.live_plan.withdraw()
        edit, boundary = candidate(text)
        if self.early:
            if not boundary or edit != self.early.live.edit:
                self.withdraw()
            return
        if (boundary and edit == self.last_edit and not self.follow_ups.pending
                and all(j.state in TERMINAL for j in self.jobs.values())):
            self.serial += 1
            goal = re.split(r",?\s+and also\b", text, maxsplit=1, flags=re.I)[0]
            self.early = self.jobs[self.serial] = Job(self.serial, goal, live=LiveEdit(edit))
            self.schedule(self.early)
        self.last_edit = edit

    def withdraw(self, *, final=False):
        self.opening.finish()
        if final:
            self.live_plan.finish()
        else:
            self.live_plan.withdraw()
        if self.early:
            self.early.live.resolve(False)
        self.early = self.last_edit = None

    def finish_speech(self, text):
        try:
            draft = self.live_plan.finish(text)
        except ValueError:
            self.withdraw(final=True)
            raise
        if getattr(self.runner, "automatic", False):
            self.opening.finish(text)
        self.last_edit = None
        if self.early:
            job, self.early = self.early, None
            try:
                goals = split_goals(text)
            except ValueError:
                job.live.resolve(False)
                raise
            keep = edit_request(goals[0]) == job.live.edit and not job.live.final.done()
            job.live.resolve(keep)
            if keep:
                if len(goals) == 1:
                    return
                self.submit(" and also ".join(goals[1:]), spoken=True, continuation=True)
                return
        if self.preview and self.preview[0] == text:
            # Keep any manual edits or decisions made while the mic was open.
            self.preview = None
            self.status()
            return
        self.preview_button("")
        self.submit(text, spoken=True, draft=draft)

    def status(self):
        jobs = []
        for job in self.jobs.values():
            if job.withdrawn:
                continue
            if self.preview and self.preview[1] is job and job.state not in {"review", "done"}:
                continue
            jobs.append(job.describe())
        self.emit({"jobs": jobs})

    def submit(self, text, *, spoken=False, provisional=False, continuation=False, draft=None):
        if text.startswith("/save "):
            parts = text.split(maxsplit=2)
            if (
                spoken
                or len(parts) != 3
                or not parts[1].isdecimal()
                or int(parts[1]) not in self.jobs
            ):
                raise ValueError("Type /save NUMBER NAME for a completed job")
            path = self.runner.workflows.save(
                self.jobs[int(parts[1])], parts[2].casefold()
            )
            self.emit({"saved": str(path)})
            return
        conversation = bool(spoken and self.runner and self.runner.conversation)
        if spoken:
            command = self.follow_ups.resolve(text, self.jobs, conversation, NUMBER)
        else:
            self.follow_ups.pending = None
            command = text
        reply = isinstance(command, Answer)
        action, target, rest = ("new", None, command.question) if reply else classify(command)
        if action == "new":
            goals = [rest] if reply else split_goals(rest)
            if (
                len(goals) + sum(j.state not in TERMINAL for j in self.jobs.values())
                > 32
            ):
                raise ValueError("Finish or stop some tasks first.")
            previous = None
            if spoken and not conversation and self.runner.context and len(goals) == 1 and re.match(
                r"^(?:(?:and )?(?:what about|how about|what else)|and (?:what|how))\b",
                goals[0], re.I,
            ):
                last = self.jobs.get(self.serial)
                if (not last or last.state != "done" or last.acted or not last.proof
                        or len(self.runner.apps) != 1
                        or any(j.state not in TERMINAL for j in self.jobs.values())):
                    raise ValueError("Ask the full question and name one app.")
                previous = last.previous_question or last.goal
            for index, goal in enumerate(goals):
                self.serial += 1
                job = self.jobs[self.serial] = Job(self.serial, goal, previous_question=previous)
                if draft and not reply and index == 0 and (goals == [text] or draft.dispatched):
                    job.draft = draft
                job.provisional = provisional
                job.standalone = not (reply or provisional or continuation) and goals == [text]
                opening = launch(goal, self.runner.apps) if getattr(self.runner, "automatic", False) else None
                if (conversation and callable(self.runner.conversation) and opening
                        and re.match(r"(?:tell me|explain|summari[sz]e|read me|"
                                     r"(?:check )?(?:what|when|where|who|whose|which|how|why|whether|"
                                     r"is|are|does|did))\b", opening.rest, re.I)):
                    job.source_app = opening.app
                # A question after an operation still needs the desktop planner to verify it.
                operation = self.runner and getattr(self.runner, "automatic", False) and re.match(
                    r"(?:scroll|switch to|zoom in|zoom out)\b", instruction(goal, self.runner.apps), re.I)
                job.conversational = reply or bool(job.source_app) or (
                    conversation and not opening and not operation and question(goal))
                if provisional:
                    self.preview = (text, job)
                self.schedule(job)
            for j in list(self.jobs.values()):
                if len(self.jobs) > 64 and j.state in TERMINAL and j.task is None:
                    del self.jobs[j.id]
        elif action != "status":
            if target != "all" and target not in self.jobs:
                raise ValueError("Unknown task number.")
            if spoken and action == "approve":
                raise ValueError("Approve the displayed action by hand.")
            for job in (
                list(self.jobs.values()) if target == "all" else [self.jobs[target]]
            ):
                if job.state in TERMINAL or job.state == "stopping":
                    if target != "all":
                        raise ValueError("This task has ended. Start another one.")
                    continue
                if action == "approve":
                    if job.state != "review":
                        raise ValueError("No action awaiting approval.")
                    job.approved = True
                elif action == "resume":
                    if job.state != "paused":
                        continue
                    job.refresh = True
                else:
                    if job.live:
                        job.live.resolve(False)
                        if job is self.early:
                            self.early = None
                    job.revision += 1
                    job.checked = None
                    asked = job.note if job.state == "paused" else ""
                    job.pending, job.approved, job.confirmation = None, False, False
                    job.note = ""
                    if action == "change":
                        job.refresh = True
                        job.workflow = None
                        job.goal += "\nCorrection: " + rest
                        job.history.append({"correction": rest, **({"asked": asked} if asked else {})})
                    else:
                        job.state = (
                            "stopping"
                            if action == "stop" and job.task
                            else ("stopped" if action == "stop" else "paused")
                        )
                    if job.task and job.state != "stopping" and job.state != "paused":
                        job.state = "queued"
                    if job.task and not self.runner.in_action(job):
                        job.task.cancel()
                    if action != "change":
                        if job.state == "stopped":
                            self.runner.release(job)
                        continue
                self.schedule(job)
        self.status()

    def schedule(self, job):
        job.state = "queued"
        if not job.task:
            job.task = asyncio.create_task(self.run(job, job.revision))
            job.task.add_done_callback(lambda task: self.finished(job, task))

    def finished(self, job, task):
        job.task = None
        if job.revision:
            job.live = None
            if job is self.early:
                self.early = None
        if job.state == "queued":
            self.schedule(job)
        elif job.state == "stopping":
            job.state = "stopped"
        if job.state in TERMINAL:
            self.runner.release(job)
        if job.withdrawn:
            self.jobs.pop(job.id, None)
        self.status()

    async def run(self, job, revision):
        try:
            if job.conversational:
                # "Set it to 30. How many are left?" asks about the result.
                edits = [j.task for j in self.jobs.values() if j.id < job.id and j.task
                         and self.runner.edits and edit_request(j.goal)]
                if edits:
                    await asyncio.wait(edits, timeout=8)
            # Order follow-ups without consuming worker slots while they wait.
            order = self.dialogue if job.conversational else nullcontext()
            async with order, self.slots:
                if job.conversational:
                    job.state = "working"
                    self.status()
                    previous = [
                        {"question": j.goal[:500], "answer": j.note[:700],
                         **({"source": j.proof["app"]} if j.proof else {})}
                        for j in self.jobs.values()
                        if j.id < job.id and j.conversational and j.state == "done"
                    ]
                    answer = await self.runner.answer(job, previous[-4:])
                    if job.revision == revision:
                        job.state, job.note = "done", answer
                    return
                while job.revision == revision:
                    job.state = "working"
                    self.status()
                    if len(job.history) >= 40:
                        raise ValueError("Step limit reached. Check the last result.")
                    state, note = await self.runner.turn(job)
                    if job.revision != revision:
                        job.pending, job.approved, job.confirmation = None, False, False
                        return
                    job.state, job.note = state, note
                    if state != "working":
                        return
        except asyncio.CancelledError:
            raise
        except Exception as e:
            if job.revision == revision:
                job.state, job.note = "failed", problem(str(e) or type(e).__name__)
            elif job.live:
                self.emit({"error": problem(str(e))})

    async def close(self):
        self.withdraw()
        self.submit("stop all")
        if self.warming:
            await asyncio.wait([self.warming], timeout=5)
        await asyncio.gather(
            *(j.task for j in self.jobs.values() if j.task), return_exceptions=True
        )
        await self.live_plan.close()
        await self.opening.close()
        await self.runner.close()
