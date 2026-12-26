"""Build a standalone Python zip application from the checked-in model."""

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from commands.phrases import frames

SOURCE = Path(__file__).resolve().parent
FILES = (
    "commands/__init__.py",
    "commands/tokens.py",
    "outline.py",
    "plan.py",
    "selector.py",
    "suggest.py",
    "weights.json",
    "windows.py",
)


def decisions() -> bytes:
    # Include refusals. Removing a rejected role could make a different
    # interpretation look unambiguous when two labels match.
    index, _ = frames()
    rows = [
        [left, right, {role: phrase.operation for role, phrase in roles.items()}]
        for (left, right), roles in index.items()
    ]
    return json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()


def build(path: Path) -> None:
    parts = {name: (SOURCE / name).read_bytes() for name in FILES}
    parts["LICENSE"] = (SOURCE.parent / "LICENSE").read_bytes()
    parts["__main__.py"] = (SOURCE / "local.py").read_bytes()
    parts["commands/phrases.py"] = (SOURCE / "commands/packed.py").read_bytes()
    parts["commands/decisions.json"] = decisions()
    with ZipFile(path, "x") as archive:
        for name, data in sorted(parts.items()):
            # A fixed timestamp keeps identical builds comparable.
            entry = ZipInfo(name)
            entry.create_system = 3
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new .pyz file")
    build(parser.parse_args().output)
