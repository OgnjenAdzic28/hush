"""Exercise only the typed goals in cases.json. Never infer a consequential click."""

import re
from time import monotonic
from guest import Blocked
from reading import parse, menus, quoted, title


class Control:
    def __init__(self, call, scrub, events):
        self.call, self.scrub, self.events = call, scrub, events
        self.screen = ""
        self.nodes = []

    def do(self, verb, *args):
        if len(self.events) >= 36:
            raise Blocked("call limit")
        event = dict(verb=verb)
        if verb in ("act", "plan"):
            event["steps"] = [
                "<window>" if i and args[i - 1] == "--window" else arg for i, arg in enumerate(args)
            ]
        self.events.append(event)
        started = monotonic()
        try:
            text = self.call(verb, *args)
        except Blocked as exc:
            event["error"] = str(exc)
            raise
        finally:
            event["elapsed_ms"] = round((monotonic() - started) * 1000, 2)
        event["state"] = self.scrub(text)
        return text

    def look(self):
        self.screen = self.do("observe", "--full")
        self.nodes = list(parse(self.screen))
        if re.search(
            r"\b(?:consent|allow access|terms and conditions|license agreement|send diagnostics|permissions?|sign in|privacy policy|check for updates automatically)\b",
            self.screen,
            re.I,
        ):
            raise Blocked("consent or account setup")
        if " has a newer window in front," in self.screen:
            raise Blocked("another dialog needs attention")
        return self.nodes

    def act(self, command, *, refresh=True):
        result = self.do("act", "--full", command)
        if not re.search(r"^# 1/1 steps\b", result, re.M) or "# stopped at step" in result:
            raise Blocked("step refused or unverified")
        if refresh:
            self.look()

    def button(self, *names):
        found = [n for n in self.nodes if n.role == "button" and n.name in names]
        return found[0] if len(found) == 1 and found[0].enabled else None

    def one(self, roles, name=None):
        found = [n for n in self.nodes if n.role in roles and (name is None or n.name == name)]
        if len(found) != 1 or not found[0].enabled:
            raise Blocked("no unique available control")
        return found[0]

    def command(self, menu, name):
        if (menu, name) not in set(menus(self.do("observe", "--menus"))):
            raise Blocked("menu action unavailable")
        self.act(f"menu {menu} > {name}")

    def new_button(self):
        candidates = [
            n
            for n in self.nodes
            if n.role == "button"
            and re.fullmatch(
                r"(?:Create (?:a )?)?New(?: Project| Document| Trace)?(?:…|\.\.\.)?", n.name
            )
        ]
        return candidates[0] if len(candidates) == 1 and candidates[0].enabled else None

    def enter(self):
        # The only permitted navigation here is to a chooser or an untitled draft.
        # Opening or saving a file and dismissing consent are outside the task.
        cancel = self.button("Cancel")
        if title(self.screen) == "Open" and cancel:
            new = self.button("New Document", "New")
            if new:
                self.act("click " + new.ref)
            else:
                self.act("click " + cancel.ref, refresh=False)
                self.act("menu File > New")
        elif new := self.new_button():
            self.act("click " + new.ref)
        elif any(n.role == "dialog" for n in self.nodes) and (
            "What’s New" in self.screen or "What's New" in self.screen
        ):
            more = self.button("Continue")
            if not more:
                raise Blocked("unrecognized welcome dialog")
            self.act("click " + more.ref)
        elif "Welcome" in self.screen:
            commands = [
                sub
                for group, sub in menus(self.do("observe", "--menus"))
                if group == "File" and re.fullmatch("New(?: Project| Document| Trace)?(?:…)?", sub)
            ]
            if len(commands) != 1:
                raise Blocked("no unique menu command for new")
            self.act("menu File > " + commands[0])

    def choice(self, options):
        def current():
            found = [n for n in self.nodes if n.role == "popup" and n.value in options]
            if len(found) != 1 or not found[0].enabled:
                raise Blocked("no unique choice")
            return found[0]

        popup = current()
        original = popup.value
        for value in [next(v for v in options if v != original), original]:
            self.act("pick " + popup.ref + " " + quoted(value))
            popup = current()
            if popup.value != value:
                raise Blocked("unverified popup change")

    def current(self, target):
        group = [n for n in self.nodes if n.role == target.role and n.indent == target.indent]
        selected = [n.name for n in group if n.selected]
        if not selected and target.role == "button":
            # A chooser may show the active item's name only on its preview image.
            names = {n.name for n in group if n.name}
            selected = [n.name for n in self.nodes if n.role == "image" and n.name in names]
        if len(selected) != 1 or not selected[0]:
            raise Blocked("no unique initial selection")
        return selected[0]

    def visit(self, labels, count):
        roles = {"row", "item", "cell", "radio", "tab", "button"}
        first = self.one(roles, labels[0])
        prior = self.current(first)
        visits = [v for v in labels if v != prior][:count]
        if len(set(visits)) != count:
            raise Blocked("not enough distinct choices")
        prev = prior
        for name in visits + [prior]:
            node = self.one({first.role}, name)
            if node.selected:
                raise Blocked("no distinct transition")
            verb = "select" if node.role == "row" else "click"
            self.act(verb + " " + node.ref)
            if (
                self.current(self.one({first.role}, name)) != name
                or self.one({first.role}, prev).selected
            ):
                raise Blocked("selection not verified")
            prev = name

    def filter(self, query):
        field = self.one({"search"})
        if field.value != "":
            raise Blocked("search already in use")

        def items():
            return {
                n.name
                for n in self.nodes
                if n.name and n.role in {"row", "item", "cell", "text", "radio"}
            }

        before = items()
        self.act("set " + field.ref + " " + quoted(query))
        shown = items()
        field = self.one({"search"})
        if field.value != query:
            raise Blocked("search value did not change")
        self.act("set " + field.ref + ' ""')
        if self.one({"search"}).value != "" or before != items():
            raise Blocked("filter was not cleared")
        if not (
            any(query.casefold() in x.casefold() for x in shown & before)
            and any(query.casefold() not in y.casefold() for y in before - shown)
        ):
            raise Blocked("no evidence the matching items were filtered")

    def execute(self, task):
        self.look()
        if task.get("entry") == "new":
            self.enter()
        if task["kind"] == "filter":
            self.filter(task["target"])
        elif task["kind"] == "choice":
            self.choice(task["options"])
        elif task["kind"] == "visit":
            self.visit(task["choices"], task["count"])
        else:
            raise Blocked("unsupported goal")
