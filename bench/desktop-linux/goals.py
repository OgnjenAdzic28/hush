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
            yield Item(
                ref,
                role,
                name or "",
                quoted if quoted is not None else plain,
                state or "",
                path[-1][1] if path else None,
            )
            path.append((indent, ref))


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

    def matches(self, roles, *labels):
        return [n for n in self.nodes if n.role in roles and (not labels or n.name in labels)]

    def draft(self, *texts):
        if not self.matches({"textarea", "document"}) and "Welcome" in self.screen:
            choices = self.matches({"button"}, "New File", "New Document") or self.matches(
                {"button"}, "New"
            )
            self.act("click " + one(choices).ref)
            self.see(lambda: "Welcome to " not in self.screen)
        if not self.matches({"textarea", "document"}):
            # A word processor may expose just a page counter, status and toolbars.
            untitled_tab = [
                n for n in self.matches({"tab"}) if re.fullmatch(r"new [1-9]\d*", n.name, re.I)
            ]
            fresh_editor = (
                len(untitled_tab) == 1
                and len(self.matches({"tab"})) == 1
                and f'· window "{untitled_tab[0].name} - ' in self.screen
                and any(n.name.startswith("UTF-") for n in self.matches({"button"}))
                and not self.matches({"field", "search", "password", "dialog"})
            )
            if not fresh_editor and (
                not (
                    re.search(r'· window "Untitled\d*"', self.screen)
                    and re.search(r"Page: 1/1\b", self.screen)
                    and any("disabled" in u.state for u in self.matches({"button"}, "Undo"))
                )
            ):
                raise Blocked("no verified blank page")
            original = self.call("see")
            if any(text in original for text in texts):
                raise Blocked("value already present")
            for i, text in enumerate(texts):
                self.act(*(["key ctrl+a"] if i else []), "type " + json.dumps(text))
                self.read()
                lines = [s.strip() for s in self.call("see").splitlines()]
                if lines.count(text) != 1 or any(earlier in lines for earlier in texts[:i]):
                    raise Blocked("draft not visible")
            return
        doc = one(self.matches({"textarea", "document"}))
        if doc.value not in ("", None):
            raise Blocked("document not empty")
        for text in texts:
            self.act("set " + doc.ref + " " + json.dumps(text))
            self.see(lambda text=text: one(self.matches({"textarea", "document"})).value == text)
            doc = one(self.matches({"textarea", "document"}))

    def sheet(self, left, a, right, b):
        # A spreadsheet without exposed cells may still have an address and a formula field.
        if not self.matches({"cell", "field"}, left):

            def current():
                refs = [n for n in self.nodes if n.role == "field" and not n.name]
                pair = [
                    (x, y)
                    for x, y in zip(refs, refs[1:])
                    if re.fullmatch(r"[A-Z]+[1-9]\d*", x.value or "")
                ]
                if len(pair) != 1:
                    raise Blocked("address bar ambiguous")
                return pair[0][0].value, pair[0][1].value

            if not any("formula" in n.name.lower() for n in self.nodes) or current() != (left, ""):
                raise Blocked("no empty starting cell")
            self.act("type " + json.dumps(a), "key Tab")
            self.see(lambda: current() == (right, ""))
            self.act("type " + json.dumps(b), "key shift+Tab")
            self.see(lambda: current() == (left, a))
            self.act("key Right")
            self.see(lambda: current() == (right, b))
            return
        for name, value in [(left, a), (right, b)]:
            self.act(f'set field "{name}" "{value}"')
            self.see(
                lambda name=name, value=value: any(
                    n.name == name and n.value == value for n in self.nodes
                )
            )
        for name, value in [(left, a), (right, b)]:
            if one(self.matches({"field", "cell"}, name)).value != value:
                raise Blocked("cell not retained")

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
                self.act(("select " if choice.role in {"row", "cell"} else "click ") + choice.ref)
                changed = True
            self.see(lambda name=name: one(self.matches({target.role}, name)).selected)
            if last and last != name and any(n.selected for n in self.matches({target.role}, last)):
                raise Blocked("multiple choices still selected")
            last = name
        if not changed:
            raise Blocked("no transition")

    def math(self, left, op, right, first, op2, factor, second):
        def display():
            # Some native displays are numeric titles of a child window.
            return [
                (n.role, n.parent, n.name if n.value is None else n.value)
                for n in self.matches({"field", "textarea", "text", "label", "window"})
                if (n.role != "window" or n.parent is not None)
                and re.fullmatch(r"-?\d+", n.name if n.value is None else n.value)
            ]

        def numbers():
            return {
                m[1]
                for line in self.call("see").splitlines()
                if (m := re.fullmatch(r"\s*(-?\d+)(?:[.,]0*)?\s*", line))
            }

        initial = display()
        previous = None if len(initial) == 1 else numbers()
        for expr, result in [(left + op + right, first), (op2 + factor, second)]:
            steps = []
            for symbol in expr + "=":
                labels = {
                    "*": ["×", "*", "Multiply", "Multiplication"],
                    "+": ["+", "Add", "Plus"],
                    "=": ["=", "Equals", "Calculate", "Equal", "Result"],
                }.get(symbol, [symbol, "Digit " + symbol])
                allowed = {x.casefold() for x in labels}
                steps.append(
                    "click "
                    + one([n for n in self.matches({"button"}) if n.name.casefold() in allowed]).ref
                )
            self.act(*steps)
            if previous is None:
                self.see(lambda result=result: display() == [(*initial[0][:2], result)])
            else:
                self.read()
                current = numbers()
                if result not in current - previous:
                    raise Blocked("no new displayed result")
                previous = current

    def search(self, query):
        def field():
            fields = self.matches({"search", "field"})
            explicit = [
                n
                for n in fields
                if n.role == "search" or re.search(r"\b(search|filter)\b", n.name, re.I)
            ]
            return one(explicit or fields)

        def names():
            return {
                n.name
                for n in self.matches({"text", "item", "row", "cell", "button", "label"})
                if n.name
            }

        if not self.matches({"search", "field"}):
            self.act("click " + one(self.matches({"button", "checkbox"}, "Search")).ref)
            self.see(lambda: bool(self.matches({"search", "field"})))
        if field().value != "":
            raise Blocked("search in use")
        original = names()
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
                    and bool(original - names())
                    and any(
                        re.search(r"\bresults?\b", n.name, re.I)
                        for n in self.matches({"group", "list", "table"})
                    )
                )
            )
            if float(self.call("see", query)) < 0.85:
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
        if names() != original and len(table) == 1 and len(self.matches({"table"})) == 1:
            # A virtual grid sometimes anchors its scroll position to the last
            # match. Check the original viewport, including the original items.
            self.act("scroll " + one(self.matches({"table"})).ref + " up 12")
        self.see(lambda: field().value == "" and names() == original)
        if drawn and float(self.call("see", query)) >= 0.68:
            raise Blocked("symbol still visible")


def solve(call, task):
    view = View(call)
    verb, *args = task
    if verb in {"visit", "visit_restore"}:
        view.visit(args, verb == "visit_restore")
    else:
        {"draft": view.draft, "math": view.math, "search": view.search, "sheet": view.sheet}[verb](
            *args
        )
