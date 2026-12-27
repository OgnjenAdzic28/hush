"""Reversible tool, dialog and window tasks in the separate transfer cohort."""

import re
from doccontrol import Agent
from guest import Blocked
from reading import title, menus, quoted


class Transfer(Agent):
    def execute(self, task):
        if task["kind"] not in {"tools", "dimensions", "windows"}:
            return super().execute(task)
        self.look()
        if task["kind"] == "tools":
            self.tools(task["choices"])
        elif task["kind"] == "dimensions":
            self.dimensions(task["size"])
        else:
            self.windows(task["views"])

    def tools(self, choices):
        roles = {"button", "radio", "checkbox", "tab"}

        def target(word):
            matches = [
                n
                for n in self.nodes
                if n.role in roles
                and re.fullmatch(
                    r"(?:create |draw )?"
                    + re.escape(word)
                    + r"(?:s| tool)?(?: and [a-z ]+)?(?: \([a-z0-9]+\))?",
                    n.name,
                    re.I,
                )
            ]
            if len(matches) != 1 or not matches[0].enabled:
                raise Blocked("no unique tool")
            return matches[0]

        def active(node):
            return node.selected or node.value == "on"

        if not any(
            n.role in roles and n.name.casefold().startswith(choices[1].casefold()) for n in self.nodes
        ):
            self.enter()
        last = choices[1]
        if not active(target(last)):
            raise Blocked("no initial tool selection")
        for label in choices:
            node = target(label)
            if active(node):
                raise Blocked("no distinct choice")
            self.act("click " + node.ref)
            if active(target(last)) or not active(target(label)):
                raise Blocked("tool not verified")
            last = label

    def dimensions(self, size):
        def in_dialog():
            return self.button("Cancel") and (
                any(n.role == "dialog" for n in self.nodes) or "New" in (title(self.screen) or "")
            )

        if not in_dialog():
            if self.new_button() or title(self.screen) == "Open":
                self.enter()
            else:
                self.command("File", "New")
        if not in_dialog():
            raise Blocked("no cancellable dialog")

        def dimension(name):
            nodes = [
                n
                for n in self.nodes
                if n.role in {"field", "stepper", "combo"}
                and n.name.rstrip(":").casefold() == name.casefold()
            ]
            if (
                len(nodes) != 1
                or not nodes[0].enabled
                or not re.fullmatch(r"\d+(?: px)?", nodes[0].value or "")
            ):
                raise Blocked("no unique numeric dimension")
            return nodes[0]

        def pixels(name):
            field = dimension(name)
            if not field.value.endswith(" px") and not any(
                n.role in {"combo", "popup"} and n.value == "px" and n.indent == field.indent
                for n in self.nodes
            ):
                raise Blocked("no pixel unit")
            return int(field.value.split()[0])

        old = {key: pixels(key) for key in size}
        if old == size:
            raise Blocked("no change")
        for key, value in size.items():
            if pixels(key) != value:
                self.act("set " + dimension(key).ref + " " + quoted(str(value)))
                if not in_dialog() or pixels(key) != value:
                    raise Blocked("dimension not verified")
        if any(pixels(k) != v for k, v in size.items()):
            raise Blocked("dimensions not retained together")
        self.act("click " + self.button("Cancel").ref)
        if in_dialog() or self.button("Cancel"):
            raise Blocked("dismissal not verified")

    def windows(self, views):
        if title(self.screen) != views[-1]:
            raise Blocked("initial window mismatch")
        opened = None
        for window in views:
            available = [
                item for menu, item in menus(self.do("observe", "--menus")) if menu == "Window"
            ]
            hide = "Hide " + opened if opened else None
            if (
                opened
                and title(self.screen) == opened
                and window == views[-1]
                and available.count(hide) == 1
                and window in available
            ):
                labels = [hide]
            else:
                labels = [item for item in available if item in {window, "Show " + window}]
            opened = window if labels == ["Show " + window] else None
            if len(labels) != 1:
                raise Blocked("no unique view command")
            self.act("menu Window > " + labels[0])
            if title(self.screen) != window:
                raise Blocked("expected window not observed")
