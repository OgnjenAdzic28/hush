"""Pinned public releases. Install only into this job's temporary directory."""

import hashlib
import subprocess
import tempfile
from pathlib import Path

from guest import check_host

KIB = 1024
URL = "https://github.com/aonez/Keka/releases/download/v1.6.8/Keka-1.6.8.dmg"
CHECKSUM = "25a4daf0492b7e3bca043c8a7ba1ae97507dd8dbf872811daf74b01f16a12125"


def run(*argv):
    subprocess.run(argv, check=True, timeout=105)


def prepare_keka(root):
    check_host()
    name = "Keka"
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
            URL,
        )
        digest = hashlib.sha256()
        with dmg.open("rb") as f:
            while data := f.read(1024 * KIB):
                digest.update(data)
        if digest.hexdigest() != CHECKSUM:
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
