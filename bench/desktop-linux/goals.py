"""Falsifiable checks on the live outline. Goal handlers never receive app names."""

import json
import re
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

    @property
    def selected(self):
        return "selected" in self.state or self.value == "on"


ROW = re.compile(r'^ *([a-z]\d+) (\w+)(?: "([^"]*)")?(?: = (?:"([^"]*)"|([^ \[]+)))?(?: \[([^]]+)\])?$')


def items(text):
    for line in text.splitlines():
        if m := ROW.fullmatch(line):
            ref, role, name, quoted, plain, state = m.groups()
            yield Item(ref, role, name or "", quoted if quoted is not None else plain, state or "")


def one(matches):
    if len(matches) != 1 or "disabled" in matches[0].state:
        raise Blocked("no unique enabled target")
    return matches[0]


class View:
    def __init__(self, call):
        self.call = call
        self.read()

    def read(self):
        self.nodes = list(items(self.call("observe", "--full")))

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
        doc = one(self.matches({"textarea", "document"}))
        if doc.value not in ("", None):
            raise Blocked("document not empty")
        for text in texts:
            self.act("set " + doc.ref + " " + json.dumps(text))
            self.see(lambda text=text: one(self.matches({"textarea", "document"})).value == text)
            doc = one(self.matches({"textarea", "document"}))

    def sheet(self, left, a, right, b):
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

    def visit(self, goals, restore):
        roles = {"row", "tab", "radio", "button", "checkbox", "item", "cell"}
        target = one(self.matches(roles, goals[0]))
        if restore:
            initial = one([x for x in self.matches({target.role}) if x.selected])
            if not initial.name or initial.name in goals:
                raise Blocked("starting choice unclear")
            goals = [*goals, initial.name]
        last = None
        for name in goals:
            choice = one(self.matches(roles, name))
            if not choice.selected:
                self.act(("select " if choice.role == "row" else "click ") + choice.ref)
            self.see(lambda name=name: one(self.matches(roles, name)).selected)
            if last and any(n.selected for n in self.matches(roles, last)):
                raise Blocked("multiple choices still selected")
            last = name

    def math(self, left, op, right, first, op2, factor, second):
        def show(value):
            return any(
                n.role in {"field", "textarea", "text", "label"} and value in {n.name, n.value}
                for n in self.nodes
            )

        for expr, result in [(left + op + right, first), (op2 + factor, second)]:
            steps = []
            for symbol in expr + "=":
                labels = {"*": ["×", "*", "Multiply"], "+": ["+", "Add"], "=": ["=", "Equals"]}.get(
                    symbol, [symbol]
                )
                steps.append("click " + one(self.matches({"button"}, *labels)).ref)
            self.act(*steps)
            self.see(lambda result=result: show(result))

    def search(self, query):
        def field():
            return one(self.matches({"search", "field"}))

        def names():
            return {
                n.name
                for n in self.matches({"text", "item", "row", "cell", "button", "label"})
                if n.name
            }

        if not self.matches({"search", "field"}):
            self.act("click " + one(self.matches({"button", "checkbox"}, "Search")).ref)
            self.read()
        if field().value != "":
            raise Blocked("search in use")
        original = names()
        self.act("set " + field().ref + " " + json.dumps(query))
        self.see(
            lambda: (
                field().value == query
                and bool(original - names())
                and any(query.casefold() in s.casefold() for s in names())
            )
        )
        self.act("set " + field().ref + ' ""')
        self.see(lambda: field().value == "" and names() == original)


def solve(call, task):
    view = View(call)
    verb, *args = task
    if verb in {"visit", "visit_restore"}:
        view.visit(args, verb == "visit_restore")
    else:
        {"draft": view.draft, "math": view.math, "search": view.search, "sheet": view.sheet}[verb](
            *args
        )
