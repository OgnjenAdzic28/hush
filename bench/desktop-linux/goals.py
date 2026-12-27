"""Verify changes in disposable editors and calculators through the live view."""

import json
import re
from itertools import pairwise

from view import Blocked, View, one


class Tasks(View):
    def draft(self, *texts):
        if (
            not self.matches({"textarea", "document", "dialog", "sheet", "alert", "password"})
            and self.matches({"button"}, "New Note")
            and all(
                len(group) == 1 and "disabled" in group[0].state
                for group in (self.matches({"button"}, "Save"), self.matches({"button"}, "Undo"))
            )
        ):
            self.act("click " + one(self.matches({"button"}, "New Note")).ref)
            self.see(
                lambda: (
                    not self.matches({"dialog", "sheet", "alert", "password"})
                    and bool(self.matches({"textarea", "document"}))
                    and one(self.matches({"textarea", "document"})).value == ""
                )
            )
        if not self.matches({"textarea", "document"}) and "Welcome" in self.screen:
            choices = self.matches({"button"}, "New File", "New Document") or self.matches(
                {"button"}, "New"
            )
            self.act("click " + one(choices).ref)
            self.see(lambda: "Welcome to " not in self.screen)
        if not self.matches({"textarea", "document"}):
            # A word processor may expose just a page counter, status and toolbars.
            untitled_tab = [
                n for n in self.matches({"tab"}) if re.fullmatch(r"new [1-9]\d*", n.name, re.IGNORECASE)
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
                if fresh_editor and self.matches({"web"}):
                    # A numbered line plus the editor's own selection, length and
                    # cursor counters avoid reading a blinking caret as text.
                    status = rf"Ln 1, Col {len(text) + 1}\s+Sel 0 \(1\)\s+{len(text)} chars?, 1 lines?"
                    if (
                        len(self.matches({"web"})) == 1
                        and len(self.matches({"text"}, "1 " + text)) == 1
                        and not any(self.matches({"text"}, "1 " + old) for old in texts[:i])
                        and any(re.fullmatch(status, n.name) for n in self.matches({"text"}))
                    ):
                        continue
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
        blank = self.matches({"cell"}, "Blank Worksheet", "Blank Workbook", "Blank Spreadsheet")
        if blank:
            template = one(blank)
            if (
                not template.selected
                or self.matches({"dialog", "field", "password", "sheet"})
                or not self.matches({"button"}, "Open Existing Document")
            ):
                raise Blocked("no verified blank template")
            self.act("double " + template.ref)
            self.see(
                lambda: (
                    not self.matches({"cell"}, template.name) and bool(self.matches({"field", "cell"}))
                )
            )
        # A spreadsheet without exposed cells may still have an address and a formula field.
        if not self.matches({"cell", "field"}, left):

            def current():
                refs = [n for n in self.nodes if n.role == "field" and not n.name]
                pair = [
                    (x, y) for x, y in pairwise(refs) if re.fullmatch(r"[A-Z]+[1-9]\d*", x.value or "")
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

    def track(self, name):
        # Check the stack on both sides of a reversible edit. Only a pristine
        # untitled timeline can start from an empty stack.
        def tracks():
            pattern = (
                r"(?:video track ?\d+|v\d+)"
                if name == "Video Track"
                else r"(?:video |audio )?track ?\d+"
            )
            return {
                n.name
                for n in self.nodes
                if n.role in {"text", "group", "item", "row", "label", "button", "cell"}
                and re.fullmatch(pattern, n.name, re.IGNORECASE)
            }

        def controls(verbs):
            return [
                n
                for n in self.matches({"button", "menuitem"})
                if n.name.rstrip("…").casefold() in verbs
            ]

        if self.matches({"dialog", "alert", "sheet"}) or "Sign in" in self.screen:
            self.call("see", "lines")
            raise Blocked("project setup")
        original = tracks()

        def inactive():
            undo = controls({"undo"})
            return len(undo) == 1 and "disabled" in undo[0].state

        def rendered():
            pattern = (
                r"(?:video track ?\d+|v\d+)"
                if name == "Video Track"
                else r"(?:video |audio )?track ?\d+"
            )
            return {
                s.strip().lower()
                for s in self.call("see").splitlines()
                if re.fullmatch(pattern, s.strip(), re.IGNORECASE)
            }

        def visible_tracks():
            return {
                m[1].lower()
                for line in self.call("see", "lines").splitlines()
                if (m := re.match(r"^\s*((?:(?:Audio|Video) )?Track ?[1-9]\d*)\b", line, re.IGNORECASE))
            }

        raster = False
        if (
            not original
            and name == "Track"
            and re.search(r'· window "\*? ?Untitled\b', self.screen)
            and self.matches({"window", "group"}, "Timeline")
            and controls({"add track"})
            and "newer window in front" not in self.screen
        ):
            original = visible_tracks()
            if not original:
                self.call("see")
                raise Blocked("track labels not readable")
            raster = True
        if not original and (
            not re.search(r'· window "Untitled\b', self.screen)
            or not self.matches({"window", "group"}, "Timeline")
            or not inactive()
            or not self.matches({"row"}, "<empty>")
            or rendered()
        ):
            raise Blocked("no verified empty timeline")
        verbs = {"add " + name.lower(), "insert " + name.lower()}
        if not controls(verbs) and self.matches({"button"}, "Timeline Menu"):
            self.press(one(self.matches({"button"}, "Timeline Menu")))
            self.read()
            if not controls(verbs | {"track operations"}):
                self.call("see", "lines")
            self.see(lambda: bool(controls(verbs | {"track operations"})))
            if not controls(verbs):
                self.act("click " + one(controls({"track operations"})).ref)
                self.see(lambda: bool(controls(verbs)))
        add = one(controls(verbs))
        self.act("click " + add.ref)
        if raster:
            self.see(
                lambda: (
                    bool(current := visible_tracks())
                    and original < current
                    and len(current) == len(original) + 1
                )
            )
        elif original:
            self.see(lambda: original < tracks() and len(tracks()) == len(original) + 1)
        else:
            self.see(lambda: not inactive() and len(tracks() or rendered()) == 1)
        undo = one(controls({"undo", "undo add " + name.lower(), "undo insert " + name.lower()}))
        self.act("click " + undo.ref)
        if raster:
            self.see(lambda: visible_tracks() == original)
        else:
            self.see(
                lambda: tracks() == original and (bool(original) or (inactive() and not rendered()))
            )

    def expression_field(self):
        fields = self.matches({"field", "textarea"})
        if (
            len(fields) != 1
            or fields[0].value != ""
            or self.matches({"password", "dialog", "sheet", "alert"})
            or self.matches({"button"}, "Send", "Post", "Agree")
        ):
            return False
        if self.matches({"text", "label"}, "Type an expression here") or self.matches(
            {"tabs"}, "Calculator"
        ):
            return True
        labels = {b.name for b in self.matches({"button"}) if "disabled" not in b.state}
        return set("0123456789=C") <= labels and not ({"+", "Add", "Plus"} & labels)

    def preview(self, expressions):
        # Some calculators erase both the expression and the live result on Return.
        # Read each pair together, before leaving the editor.
        if any(n.name.startswith("Current result:") for n in self.nodes):
            raise Blocked("result already present")
        for index, (expr, expected) in enumerate(expressions):
            if not re.fullmatch(r"[0-9+*]+", expr):
                raise Blocked("invalid keypad operation")
            self.act(*(["key ctrl+a"] if index else []), "type " + json.dumps(expr))

            def exact(expr=expr, expected=expected):
                field = one(self.matches({"field", "textarea"}))
                results = [
                    n.name
                    for n in self.matches({"text", "label"})
                    if n.name.startswith("Current result:")
                ]
                return field.value == expr and results == ["Current result: " + expected]

            self.see(exact)

    def math(self, left, op, right, first, op2, factor, second):
        def display():
            # Some native displays are numeric titles of a child window.
            return [
                (n.role, n.parent, n.name if n.value is None else n.value)
                for n in self.matches({"field", "textarea", "text", "label", "window"})
                if (n.role != "window" or n.parent is not None)
                and re.fullmatch(r"-?\d+", n.name if n.value is None else n.value)
            ]

        def numbers(*layout):
            return {
                m[1]
                for line in self.call("see", *layout).splitlines()
                if (m := re.fullmatch(r"\s*(?:=\s*)?(-?\d+)(?:[.,]0*)?\s*", line))
            }

        field = self.expression_field()
        if field and self.matches({"text", "label"}, "Type an expression here"):
            self.preview([(left + op + right, first), (first + op2 + factor, second)])
            return
        initial = display()
        previous = None if len(initial) == 1 else numbers()
        for expr, result in [(left + op + right, first), (op2 + factor, second)]:
            steps = []
            for symbol in "" if field else expr + "=":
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
            if self.matches({"dialog", "sheet", "alert", "password"}) or any(
                n.name.casefold() in {"send", "post", "agree"} for n in self.matches({"button"})
            ):
                raise Blocked("unexpected calculator state")
            if field:
                if not re.fullmatch(r"[0-9+*]+", expr):
                    raise Blocked("invalid keypad operation")
                steps = ["type " + json.dumps(expr), "key Return"]
            self.act(*steps)
            if previous is None:
                self.see(lambda result=result: display() == [(*initial[0][:2], result)])
            else:
                self.read()
                if field and len(display()) == 1 and display()[0][-1] == result:
                    current = {result}
                else:
                    current = numbers()
                    if field and result not in current - previous:
                        current = numbers("lines")
                if result not in current - previous:
                    raise Blocked("no new displayed result")
                previous = current


def solve(call, task):
    view = Tasks(call)
    verb, *args = task
    if verb in {"visit", "visit_restore"}:
        view.visit(args, verb == "visit_restore")
    else:
        {
            "draft": view.draft,
            "math": view.math,
            "search": view.search,
            "sheet": view.sheet,
            "track": view.track,
        }[verb](*args)
