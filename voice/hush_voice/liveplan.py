"""A short, cancellable planning turn for the part the speaker has repeated."""

import asyncio
from dataclasses import dataclass, field
import re

from .dialogue import polite
from .launch import launch
from .wording import title


def words(text):
    return re.findall(r"[\w’'-]+", text.casefold())


def extends(text, prefix):
    return words(text)[:len(prefix)] == prefix


def stable(previous, text):
    old = words(previous)
    # Keep the speaker's punctuation and case for the model.
    end = 0
    for i, match in enumerate(re.finditer(r"[\w’'-]+", text)):
        if i >= len(old) or old[i] != match[0].casefold():
            break
        end = match.end()
    return text[:end]


def named_app(text, apps):
    request = launch(text, apps)
    if request:
        return request.app
    matches = [a for a in apps if re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", text, re.I)]
    if len(matches) == 1:
        return matches[0]
    if not matches and len(apps) == 1:
        return apps[0]
    return None


def background(listing, app):
    return listing.strip() == f"{app} · running"


def instruction(text, apps):
    text = polite(text)
    opening = launch(text, apps)
    if opening:
        return polite(opening.rest)
    if re.match(r"^(?:in|using) ", text, re.I) and (app := named_app(text, apps)):
        text = re.sub(r"^(?:in|using) " + re.escape(app) + r"[,.:]? +", "", text, flags=re.I)
    return polite(text)


def view_request(text, apps):
    # Keep qualifiers on the first action. Only remove an app name that
    # matches the actual target, so "in Safari" cannot select another app.
    goal = re.split(r",? +(?:and|then)\b", instruction(text, apps), 1, flags=re.I)[0].strip(" .,!?")
    if app := named_app(text, apps):
        goal = re.sub(r" (?:in|using) " + re.escape(app) + r"$", "", goal, flags=re.I)
    return goal


def scroll_request(goal, screen):
    direction = re.fullmatch(r"scroll (?:back )?(down|up)", goal, re.I)
    if direction:
        refs = re.findall(r"^ *([a-z]\d+) (?:web|scroll|list|textarea)\b", screen, re.M)
        if len(refs) == 1:
            return f"scroll {refs[0]} {direction[1].lower()} 16"


def navigation(goal, step, screen):
    """Bind a model proposal to a spoken view change, never to arbitrary input."""
    if (not title(screen) or " also has window " in screen or
            re.search(r"^ *\w+ (?:sheet|dialog|popover) ", screen, re.M)):
        return None
    if step == scroll_request(goal, screen):
        return step
    for ref, role, label in re.findall(
            r'^ *([bp]\d+) (tab|button) "([\w -]{2,40})"(?: = "0")? *$', screen, re.M):
        if step not in (f"click {ref}", f'click {role} "{label}"', f"select {ref}"):
            continue
        if role == "button" and label not in (
            "Zoom In", "Zoom Out", "Show Sidebar", "Hide Sidebar", "Previous Page", "Next Page",
            "Today", "next day", "previous day", "next month", "previous month",
        ):
            continue
        verb = r"(?:switch to|go to|show|open|select|use|bring up|click|press) (?:the )?"
        if label in ("Zoom In", "Zoom Out", "Show Sidebar", "Hide Sidebar"):
            verb = f"(?:{verb})?"
        if (screen.count(f'{role} "{label}"') == 1 and
                re.fullmatch(rf"{verb}{re.escape(label)}(?: {role})?", goal, re.I)):
            return f"click {ref}"
    return None


def actionable(text):
    return not re.search(
        r"\b(?:no|not|never|don['’]?t|if|unless|except|before|actually|instead|stop|pause|"
        r"cancel|approve|hold on|wait|ignore)\b", text, re.I)


@dataclass
class Draft:
    goal: str
    history: list = field(default_factory=list)
    previous_question = None
    listening = True
    dispatched: bool = False
    performed: list = field(default_factory=list)
    suggestion: str = ""


class LivePlan:
    def __init__(self, runner, emit):
        self.runner, self.emit = runner, emit
        self.previous = self.latest = ""
        self.draft = self.task = None
        self.tasks = set()
        self.attempts = 0

    def partial(self, text):
        prefix = stable(self.previous, text)
        self.previous = self.latest = text
        if self.draft:
            if self.draft.dispatched:
                return
            if not self.current(self.draft):
                self.cancel()
                self.draft = None
                return
            if (not self.task.done() or self.draft.suggestion
                    or len(words(prefix)) < len(words(self.draft.goal)) + 3):
                return
        opening = launch(prefix, self.runner.apps)
        if (not self.runner.planner or len(words(prefix)) < 4 or not actionable(text)
                or words(prefix)[-1] in {"and", "to", "the", "a", "switch", "scroll", "back", "show"}
                or (opening and not opening.rest)
                or re.fullmatch(r"(?:in|using) " + re.escape(named_app(prefix, self.runner.apps) or ""), prefix, re.I)
                or self.attempts >= 2 or self.tasks or not self.runner.apps):
            return
        self.attempts += 1
        self.draft = Draft(prefix)
        self.task = asyncio.create_task(self.plan(self.draft))
        self.tasks.add(self.task)
        self.task.add_done_callback(self.tasks.discard)

    def current(self, draft):
        return (draft is self.draft and actionable(self.latest)
                and extends(self.latest, words(draft.goal)))

    def cancel(self):
        if self.task and not self.task.done() and not self.draft.dispatched:
            self.task.cancel()
        self.task = None

    def withdraw(self):
        # A partial can briefly lose the wake word. Keep an in-flight
        # action or its receipt until this utterance actually ends.
        if not (self.draft and self.draft.dispatched):
            self.finish()

    def finish(self, text=""):
        draft = self.draft
        self.cancel()
        self.previous = self.latest = ""
        self.draft = None
        self.attempts = 0
        if draft and draft.dispatched and text:
            apps = self.runner.apps
            first = re.split(r",?\s+and also\b", text, 1, flags=re.I)[0]
            if (named_app(first, apps) != named_app(draft.goal, apps)
                    or view_request(first, apps).casefold() != view_request(draft.goal, apps).casefold()):
                raise ValueError("The view may have changed. Check it before repeating the request.")
            return draft
        if draft and extends(text, words(draft.goal)) and actionable(text):
            return draft

    async def close(self):
        self.finish()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    async def plan(self, draft):
        session = self.runner.factory(0)
        try:
            async with asyncio.timeout(15):
                await self.run(draft, session)
        except Exception:
            # A planner outage or stale reference must never block the final turn.
            self.emit({"planning": "deferred"})
        finally:
            await session.close()

    async def run(self, draft, session):
        apps = self.runner.apps
        app = named_app(draft.goal, apps)
        goal = view_request(draft.goal, apps)
        for _ in range(2):
            if not self.current(draft):
                return
            if app:
                async with self.runner.lock(app):
                    if not self.current(draft):
                        return
                    screen = await session.call("observe", app=app, full=True, native=True)
                draft.history.append({"app": app, "outline": screen[:9000], "step": None})
            if not self.current(draft):
                return
            if app and (direct := scroll_request(goal, screen)):
                plan = {"app": app, "step": direct}
            else:
                self.emit({"planning": "started"})
                plan = await self.runner.planner(draft, apps)
            if not self.current(draft) or not isinstance(plan, dict):
                return
            kind = next((key for key in ("step", "read", "ask", "done") if key in plan), "none")
            self.emit({"planning": "returned", "kind": kind})
            target = plan.get("app")
            if target not in apps:
                return
            if set(plan) == {"app", "read"} and plan["read"] is True and target != app:
                app = target
                continue
            if (set(plan) != {"app", "step"} or not app or target != app
                    or not isinstance(plan["step"], str) or named_app(draft.goal, apps) != app
                    or named_app(self.latest, apps) != app):
                return
            if plan["step"].isprintable():
                draft.suggestion = plan["step"][:512]
            step = navigation(goal, plan["step"], screen)
            if not step or not self.current(draft) or re.search(
                    r"\b(?:say|dictate|repeat|write|draft|type|quote)\b", self.latest, re.I):
                return
            async with self.runner.lock(app):
                fresh = await session.call("observe", app=app, full=True, native=True)
                if (title(fresh) != title(screen) or navigation(goal, plan["step"], fresh) != step
                        or not background(await session.call("apps", query=app), app)):
                    return
                if (not self.current(draft) or named_app(self.latest, apps) != app
                        or view_request(self.latest, apps).casefold() != goal.casefold()):
                    return
                draft.dispatched = True
                receipt = await session.call("act", app=app, window=title(fresh), steps=[step])
                if not receipt.startswith("# 1/1 steps") or "# stopped" in receipt:
                    return
                draft.suggestion = ""
                draft.performed.append({"app": app, "step": step, "window": title(fresh)})
                self.emit({"planning": "acted", "app": app, "step": step})
                return
