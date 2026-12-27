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
                and path[-1][2:] == ("group", name)
                and path[-2][2] == "toolbar"
            ):
                parent = path[-2][1]
            if role in {"button", "radio", "checkbox"} and name:
                tool = re.fullmatch(r"(.+?) Tool(?: \([^)]*\))?(?::.*)?", name, re.I)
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
                r"^ *" + re.escape(node.ref) + r' checkbox "[^"]+ Tool(?: |:|")', self.screen, re.M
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
                and re.fullmatch(pattern, n.name, re.I)
            }

        def controls(verbs):
            return [
                n
                for n in self.matches({"button", "menuitem"})
                if n.name.rstrip("…").casefold() in verbs
            ]

        if self.matches({"dialog", "alert", "sheet"}) or "Sign in" in self.screen:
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
                if re.fullmatch(pattern, s.strip(), re.I)
            }

        def visible_tracks():
            return {
                m[1].lower()
                for line in self.call("see", "lines").splitlines()
                if (m := re.match(r"^\s*((?:(?:Audio|Video) )?Track ?[1-9]\d*)\b", line, re.I))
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
        if not original:
            if (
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
                    bool((current := visible_tracks()))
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
        if self.matches({"text", "label"}, "Type an expression here"):
            return True
        labels = {b.name for b in self.matches({"button"}) if "disabled" not in b.state}
        return set("0123456789=C") <= labels and not ({"+", "Add", "Plus"} & labels)

    def math(self, left, op, right, first, op2, factor, second, *, typing=False, start=None):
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

        initial = display()
        previous = None if len(initial) == 1 else numbers()
        state = ("ui", initial) if previous is None else ("ocr", sorted(previous))
        if start is not None and state != start:
            raise Blocked("display did not reset")
        field = start is None and self.expression_field()
        if not field:
            self.start_values = state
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
            if (start is not None or field) and (
                self.matches({"dialog", "sheet", "alert", "password"})
                or any(n.name.casefold() in {"send", "post", "agree"} for n in self.matches({"button"}))
            ):
                raise Blocked("unexpected calculator state")
            if typing or field:
                if not re.fullmatch(r"[0-9+*]+", expr) or (typing and start is None):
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
                        re.search(r"\bresults?\b", n.name, re.I)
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


def solve(call, task):
    view = View(call)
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
    return getattr(view, "start_values", None)
