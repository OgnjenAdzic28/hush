"""Falsifiable checks on the live outline. Goal handlers never receive app names."""

import json
import re
import unicodedata
from dataclasses import dataclass
from time import monotonic


class Blocked(Exception):
    pass


@dataclass(frozen=True)
class Item:
    ref: str
    role: str
    name: str
    value: str | None
    state: str
    parent: str | None

    @property
    def selected(self):
        return not any(s in self.state for s in ("mixed", "disabled", "busy")) and (
            "selected" in self.state
            or self.value == "on"
            or (self.role == "button" and "checked" in self.state.split(", "))
        )


ROW = re.compile(r'^ *([a-z]\d+) (\w+)(?: "([^"]*)")?(?: = (?:"([^"]*)"|([^ \[]+)))?(?: \[([^]]+)\])?$')


def items(text):
    path = []
    for line in text.splitlines():
        if m := ROW.fullmatch(line):
            ref, role, name, quoted, plain, state = m.groups()
            indent = len(line) - len(line.lstrip())
            while path and path[-1][0] >= indent:
                path.pop()
            parent = path[-1][1] if path else None
            if (
                role == "button"
                and name
                and len(path) >= 2
                and path[-1][3] == name
                and (path[-2][2], path[-1][2]) in {("toolbar", "group"), ("table", "cell")}
            ):
                parent = path[-2][1]
            if role in {"button", "radio", "checkbox"} and name:
                # Toolkits can include shortcut and help text in a button's name.
                name = name.partition(r"\nShortcut key: ")[0]
                tool = re.fullmatch(r"(.+?) Tool(?: \([^)]*\))?(?::.*)?", name, re.IGNORECASE)
                if tool:
                    name = tool[1]
            yield Item(
                ref,
                role,
                name or "",
                quoted if quoted is not None else plain,
                state or "",
                parent,
            )
            path.append((indent, ref, role, name))


def one(matches):
    if len(matches) != 1 or "disabled" in matches[0].state:
        raise Blocked("no unique enabled target")
    return matches[0]


class View:
    def __init__(self, call):
        self.call = call
        self.read()

    def read(self):
        self.screen = self.call("observe", "--full")
        self.nodes = list(items(self.screen))

    def see(self, predicate):
        until = monotonic() + 1.5
        while True:
            self.read()
            if predicate():
                return
            if monotonic() >= until:
                raise Blocked("result not verified")

    def act(self, *steps):
        self.call("act", *steps)

    def press(self, node):
        # A toolkit's Toggle may only flip one boolean in a tool palette.
        # Use Hush's verified center on the private screen to activate the tool.
        if (
            node.role == "checkbox"
            and re.search(
                r"^ *" + re.escape(node.ref) + r' checkbox "[^"]+ Tool(?: |:|")',
                self.screen,
                re.MULTILINE,
            )
            or (node.role == "button" and node.name == "Timeline Menu")
        ):
            point = self.call("controls", node.ref)
            if not re.fullmatch(r"\d+,\d+", point):
                raise Blocked("no exact control bounds")
            self.act("click " + point)
        else:
            self.act(("select " if node.role in {"row", "cell"} else "click ") + node.ref)

    def matches(self, roles, *labels):
        return [n for n in self.nodes if n.role in roles and (not labels or n.name in labels)]

    def locate(self, name, roles):
        # A table often exposes only the current viewport. Do not infer a
        # selection from a scroll or act on a stale ref after the viewport moves.
        seen = set()
        previous = None
        for _ in range(8):
            if hits := self.matches(roles, name):
                return one(hits)
            table = one(self.matches({"table"}))
            visible = tuple(n.name.casefold() for n in self.matches({"cell"}) if n.name)
            if len(visible) < 2 or visible != tuple(sorted(visible)):
                self.call("see", "lines")
                raise Blocked("no ordered search range")
            direction = "up" if name.casefold() < visible[0] else "down"
            if visible[0] <= name.casefold() <= visible[-1] or (visible, direction) in seen:
                raise Blocked("choice not found")
            seen.add((visible, direction))
            step = 1 if previous and previous != direction else max(2, min(len(visible) // 6, 5))
            self.act(f"scroll {table.ref} {direction} {step}")
            self.read()
            previous = direction
        raise Blocked("scroll budget")

    def visit(self, goals, restore):
        roles = {"row", "tab", "radio", "button", "checkbox", "item", "cell"}
        start = list(self.nodes)
        target = self.locate(goals[0], roles)
        if restore:
            initial = one(
                [x for x in start if x.role == target.role and x.parent == target.parent and x.selected]
            )
            if not initial.name:
                raise Blocked("starting choice unclear")
            goals = [*goals, initial.name]
        last = None
        changed = False
        for index, name in enumerate(goals):
            choice = target if index == 0 else self.locate(name, {target.role})
            if choice.parent != target.parent:
                raise Blocked("choice group changed")
            if not choice.selected:
                self.press(choice)
                changed = True
            self.see(lambda name=name: one(self.matches({target.role}, name)).selected)
            if last and last != name and any(n.selected for n in self.matches({target.role}, last)):
                raise Blocked("multiple choices still selected")
            last = name
        if not changed:
            raise Blocked("no transition")

    def search(self, query):
        def field():
            fields = self.matches({"search", "field"})
            explicit = [
                n
                for n in fields
                if n.role == "search" or re.search(r"\b(search|filter)\b", n.name, re.IGNORECASE)
            ]
            return one(explicit or fields)

        def names():
            return {
                n.name
                for n in self.matches({"text", "item", "row", "cell", "button", "label"})
                if n.name
            }

        def toggle():
            return one(self.matches({"button", "checkbox"}, "Search"))

        def selection():
            return [(n.role, n.name) for n in self.nodes if n.selected and n.name]

        prior = selection()
        revealed = not self.matches({"search", "field"})
        if revealed:
            if toggle().selected:
                raise Blocked("search already active")
            self.act("click " + toggle().ref)
            self.see(lambda: bool(self.matches({"search", "field"})))
        if field().value != "":
            raise Blocked("search in use")

        def cells():
            return [(n.ref, n.name) for n in self.matches({"cell"})]

        def filters():
            return [(n.name, n.value) for n in self.matches({"combo"})]

        def history():
            return self.matches({"button"}, "Previous in History", "Go Back", "Back")

        def visible(excluding):
            return [(n.role, n.name) for n in self.nodes if n.name and n.role not in excluding]

        original = names()
        rows = cells()
        controls = visible({"cell", "text"})
        combos = filters()
        previous = history()
        table = self.matches({"table"})
        try:
            glyph = unicodedata.lookup(query.upper())
        except KeyError:
            glyph = None
        # A field echo, an empty result page or a generic results heading
        # alone are insufficient. Require the item itself to appear.
        drawn = bool(glyph and not table and not self.matches({"cell", "item"}))
        if drawn and float(self.call("see", query)) >= 0.68:
            raise Blocked("symbol already visible")
        self.act("set " + field().ref + " " + json.dumps(query))
        if drawn:
            self.see(
                lambda: (
                    field().value == query
                    and any(
                        re.search(r"\bresults?\b", n.name, re.IGNORECASE)
                        for n in self.matches({"group", "list", "table"})
                    )
                )
            )
            until = monotonic() + 1.5
            while float(self.call("see", query)) < 0.85:
                if monotonic() >= until:
                    raise Blocked("symbol not verified")
        else:
            self.see(
                lambda: (
                    field().value == query
                    and bool(original - names())
                    and any(query.casefold() in s.casefold() or (glyph and glyph in s) for s in names())
                )
            )
        self.act("set " + field().ref + ' ""')
        self.see(lambda: field().value == "")
        if (
            len(previous) == 1
            and "disabled" in previous[0].state
            and combos
            and filters() != combos
            and len(history()) == 1
            and history()[0].name == previous[0].name
        ):
            self.act("click " + one(history()).ref)
            self.see(lambda: field().value == "" and filters() == combos)

        def restored():
            if field().value != "" or filters() != combos:
                return False
            if len(table) == 1 and rows and not combos:
                # A virtual table can load more rows below the initial viewport.
                # Require every original cell, including duplicates, in order.
                return (
                    len(self.matches({"table"})) == 1
                    and cells()[: len(rows)] == rows
                    and controls == visible({"cell", "text"})
                    and original <= names()
                )
            return names() == original

        if len(table) == 1 and len(self.matches({"table"})) == 1:
            # Some grids preserve the last match as the scroll anchor.
            for _ in range(4):
                if restored() or not rows or combos:
                    break
                self.act("scroll " + one(self.matches({"table"})).ref + " up 64")
                self.read()
        self.see(restored)
        if drawn and revealed and toggle().selected:
            self.act("click " + toggle().ref)
            self.see(
                lambda: (
                    not self.matches({"search", "field"})
                    and not toggle().selected
                    and selection() == prior
                )
            )
        if drawn:
            until = monotonic() + 1.5
            while float(self.call("see", query)) >= 0.68:
                if monotonic() >= until:
                    raise Blocked("symbol still visible")
