"""Only native Hush bounds, only in the guest. No image positions."""

import json
import re


def target(screen, ref, view):
    def ensure(ok):
        if not ok:
            raise ValueError("control no longer available")

    head = re.search(r'^# (.+?) · window ("(?:[^"\\]|\\.)*") (\d+)x(\d+)', screen, re.MULTILINE)
    ensure(head and "newer window in front" not in screen and "also has window" not in screen)
    width, height = map(int, head.groups()[-2:])
    ensure(view["version"] == 1 and view["app"] == head[1] and view["title"] == json.loads(head[2]))
    ensure(view["window_points"] == [width, height])
    (source,) = [s.strip() for s in screen.splitlines() if s.strip().startswith(ref + " ")]
    (node,) = [v for v in view["elements"] if v["ref"] == ref]
    ensure(node["line"].strip() == source)
    ensure(re.match(r'^(?:c\d+ checkbox ".*? Tool(?: |:|")|b\d+ button "Timeline Menu")', source))
    ensure(not re.search(r"\b(?:disabled|busy|mixed|hidden|offscreen)\b", source))
    ensure(node["frame"] and len(node["frame"]) == 4)
    x, y, w, h = node["frame"]
    ensure(
        4 <= w <= width
        and 4 <= h <= height
        and x >= 0
        and y >= 0
        and x + w <= width
        and y + h <= height
    )
    a, b = round(x + w / 2), round(y + h / 2)
    for item in view["elements"]:
        if item["ref"] == ref:
            continue
        role = item["line"].split()[1]
        ensure(role not in ("dialog", "alert", "sheet", "password"))
        if item["frame"] and role in (
            "checkbox",
            "radio",
            "button",
            "field",
            "search",
            "menuitem",
            "link",
        ):
            i, j, u, v = item["frame"]
            ensure(not (i <= a < i + u and j <= b < j + v))
    return f"{a},{b}"
