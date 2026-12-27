"""Parse only the live Hush outline. All commands are built from validated refs and quoted targets."""

import json
import re
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Node:
    indent: int
    ref: str
    role: str
    name: str
    value: str | None
    states: frozenset[str]

    @property
    def selected(self):
        return "selected" in self.states or self.role in {"radio", "tab"} and self.value in ("on", "1")

    @property
    def enabled(self):
        return not self.states & {"disabled", "hidden", "mixed"}


LINE = re.compile(
    r'^( *)([a-z]\d+) ([\w-]+)(?: "([^"]*)")?(?: = (?:"([^"]*)"|([^ \[\]]+)))?(?: \[([\w, -]+)\])?$'
)
HEADER = re.compile(r'^# (.+?) · window "([^"]*)" \d+x\d+', re.MULTILINE)


def raw_nodes(screen):
    for line in screen.splitlines():
        m = LINE.fullmatch(line)
        if not m:
            continue
        pad, ref, role, name, value, plain, flags = m.groups()
        yield Node(
            len(pad),
            ref,
            role,
            name or "",
            value if value is not None else plain,
            frozenset(flags.split(", ")) if flags else frozenset(),
        )


def parse(screen):
    """Use unambiguous relationships. Never merge siblings with matching values."""
    nodes = list(raw_nodes(screen))
    children = {}
    path = []
    for n in nodes:
        while path and path[-1].indent >= n.indent:
            path.pop()
        if path:
            children.setdefault(path[-1].ref, []).append(n)
        path.append(n)
    for n in nodes:
        parts = children.get(n.ref, [])
        if n.role == "row" and not n.name:
            labels = [
                (part.name or part.value)
                for part in parts
                if part.role in {"text", "field", "cell"} and (part.name or part.value)
            ]
            if len(labels) == 1:
                n = replace(n, name=labels[0])
        controls = [p for p in parts if p.role != "menu"]
        if n.role == "popup" and len(controls) == 1:
            child = controls[0]
            if child.role == "popup" and not child.name and n.value == child.value and n.enabled:
                continue
        yield n


def title(screen):
    m = HEADER.search(screen)
    return m[2] if m else None


def quoted(s):
    if not isinstance(s, str) or not s.isprintable() or set(s) & set('{}\\"') or len(s) > 110:
        raise ValueError("unsafe literal")
    return json.dumps(s, ensure_ascii=False)


def menus(screen):
    for line in screen.splitlines():
        top, _, tail = line.partition(": ")
        if top.startswith("#"):
            continue
        for item in tail.split(" · "):
            if item.endswith(" (off)"):
                continue
            name = item.partition(" [")[0]
            if not name:
                continue
            yield top, name
