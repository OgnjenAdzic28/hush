"""Parse only the live Hush outline. All commands are built from validated refs and quoted targets."""

from dataclasses import dataclass
import re
import json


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
HEADER = re.compile(r'^# (.+?) · window "([^"]*)" \d+x\d+', re.M)


def parse(screen):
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
