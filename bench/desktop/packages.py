"""Pinned public releases. Install only into this job's temporary directory."""

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from guest import check_host

KIB = 1024
HERE = Path(__file__).parent


def run(*argv):
    subprocess.run(argv, check=True, timeout=105)


def install(root, name, source):
    with tempfile.TemporaryDirectory(dir=root) as temp:
        dmg = Path(temp) / "app.dmg"
        run(
            "curl",
            "--fail",
            "--location",
            "--max-time",
            "90",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "-o",
            dmg,
            source["url"],
        )
        digest = hashlib.sha256()
        with dmg.open("rb") as f:
            while data := f.read(1024 * KIB):
                digest.update(data)
        if digest.hexdigest() != source["sha256"]:
            raise ValueError("download checksum failed")
        mount = root / ("volume-" + name)
        run("hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, dmg)
        try:
            app = mount / f"{name}.app"
            if app.is_symlink() or not app.is_dir():
                raise ValueError("missing bundle")
            run("codesign", "--verify", "--deep", "--strict", app)
            target = root / f"{name}.app"
            run("ditto", app, target)
            run("codesign", "--verify", "--deep", "--strict", target)
            return target
        finally:
            run("hdiutil", "detach", mount)


def prepare(root, names):
    check_host()
    sources = json.loads((HERE / "packages.json").read_text())
    result = {}
    for name in names:
        try:
            result[name] = install(root, name, sources[name])
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            # A failed download must not launch a similarly named or partially copied app.
            print("Unavailable:", name, type(exc).__name__)
    return result
