"""Extract training decisions from a local copy of the published Aside benchmark traces.

Recorded tool calls are text. Never execute them or replay a page.
Only a control present in the immediately preceding snapshot is eligible.
"""

import html
import json
import re
from hashlib import sha256
from urllib.parse import urlsplit

# Only an explicit action ref and its verb serve as the label.
refpat = re.compile(
    r"""\.locator\(\s*['"](?:[a-z]+:)?(e\d+)['"]\s*\)\s*\.\s*(click|fill|selectOption|check|uncheck|press|hover|dblclick|type|focus|getAttribute|innerText|textContent)\s*\("""
)
snap = re.compile(
    r'^\s*-\s+([a-zA-Z][\w-]*)(?:\s+"((?:[^"\\]|\\.)*)")?[^\n]*?\[ref=(e\d+)\]',
    re.MULTILINE,
)
failure = re.compile(
    r"^\s*(?:Error:|TimeoutError|Traceback|Error executing|Request failed|❌)",
    re.IGNORECASE,
)
inactive = re.compile(
    r"\b(?:password|passcode|card number|secret|credit card|cvv|social security number)\b",
    re.IGNORECASE,
)
bad = re.compile(
    r"\b(?:post|publish|tweet|share|pay|purchase|send|reply|forward|retweet|checkout|place order|delete|remove account|subscribe|authorize|verify identity|confirm order|buy now|transfer money)\b",
    re.IGNORECASE,
)
hide = re.compile(
    r"https?://\S+|[\w.+-]+@[\w.-]+\.[A-Za-z]+|\b\d{6,}\b|\b[0-9a-f]{16,}\b",
    re.IGNORECASE,
)


def clean(x):
    return " ".join(hide.sub(" ", html.unescape(x)).split())[:360]


def number(s):
    return int(sha256(s.encode()).hexdigest()[:8], 16)


def unquote(x):
    try:
        return json.loads(x)
    except (ValueError, TypeError):
        return x


def unroll(line):
    if not line.startswith("repl(") or not line.endswith(")"):
        return None
    try:
        values = json.loads("[" + line[5:-1] + "]")
    except ValueError:
        return None
    return (
        tuple(values)
        if len(values) == 2 and all(isinstance(x, str) for x in values)
        else None
    )


def mind(text):
    # A tool input, its program and its result are distinct. Parse only that triple.
    request = re.compile(
        r"^\[\d+\] tool_call: repl\(([^<\n]+)\)\n<request>\n(.*?)\n</request>\n<result[^>]*>\n(.*?)\n</result>",
        re.DOTALL | re.MULTILINE,
    )
    for label, program, result in request.findall(text):
        yield unquote(label), program, result


def bu(text):
    pair = None
    for s in text.split("\n"):
        if s.startswith("tool: "):
            pair = unroll(s[6:])
        elif s.startswith("→ "):
            response = unquote(s[2:])
            if pair and isinstance(response, str):
                yield *pair, response
            pair = None


def odyssey(f):
    for line in (f.parent / "steps.jsonl").read_text(encoding="utf-8").split("\n"):
        if not line.strip():
            continue
        item = json.loads(line)
        pair = unroll(item.get("action_line") or "")
        if pair:
            response = unquote(item.get("response", ""))
            if isinstance(response, str):
                yield *pair, response


def steps(suite, f):
    if suite == "mind2web":
        return mind((f.parent / "trajectory.txt").read_text(encoding="utf-8"))
    if suite == "bu-bench-v1":
        return bu((f.parent / "bu-trajectory.txt").read_text(encoding="utf-8"))
    return odyssey(f)


def host(url):
    try:
        name = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    suffix = (
        3
        if name.endswith((".co.uk", ".com.au", ".github.io", ".co.jp", ".co.in"))
        else 2
    )
    return ".".join(name.split(".")[-suffix:])


def snapshot(body):
    names = {}
    for role, label, ref in snap.findall(body):
        name = clean(label.replace('\\"', '"'))
        role = role.lower()
        key = (role, name)
        if ref in names and names[ref] != key:
            return {}
        names[ref] = key
    return names


def demonstrated(hint, program, tree):
    if not hint or not 2 <= len(tree) <= 600 or re.search(r"\be\d+\b", hint):
        return
    prior = []
    for ref, verb in refpat.findall(program):
        if ref in tree:
            name = tree[ref][1]
            if not (inactive.search(name) or bad.search(name)):
                target = list(tree).index(ref)
                yield verb, hint, tuple(tree.values()), tuple(prior[-6:]), target
                prior.append(target)
        # Even a click we cannot label can replace the page.
        if verb in ("click", "dblclick", "press"):
            break


def examples(source, fold):
    seen = set()
    for f in sorted(source.glob("*/results/**/result.json")):
        suite = f.relative_to(source).parts[0]
        if suite not in ("mind2web", "odysseys", "bu-bench-v1"):
            continue
        result = json.loads(f.read_text(encoding="utf-8"))
        if (
            result.get("outcome") != "success"
            or result.get("perfect", True) is not True
        ):
            continue
        site = host(result.get("website") or "")
        tree = {}
        cases = []
        for hint, program, reply in steps(suite, f):
            if not isinstance(hint, str):
                continue
            if not site:
                match = re.search(r"""https?://[^'"\s()<>/]+""", program)
                if match:
                    site = host(match[0])
            if failure.search(reply):
                tree = {}
                continue
            for example in demonstrated(clean(hint), program, tree):
                if example not in seen:
                    seen.add(example)
                    cases.append(example)
            tree = snapshot(reply)
        # Group by starting domain so two runs of the same task stay together.
        group = site or ("unknown-" + suite)
        partition = "dev" if number("site:20261227:" + group) % 5 == 0 else "train"
        if partition == fold:
            for _, hint, items, prior, target in cases:
                yield hint, items, prior, target
