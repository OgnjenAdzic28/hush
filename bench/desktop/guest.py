"""One Hush target at a time in a fresh GitHub-hosted macOS VM."""

import os
import plistlib
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path


class Blocked(Exception):
    """A bounded failure suitable for reporting without leaking the outline."""


def check_host():
    env = os.environ
    if not (
        sys.platform == "darwin"
        and env.get("GITHUB_ACTIONS") == "true"
        and env.get("RUNNER_ENVIRONMENT") == "github-hosted"
        and env.get("RUNNER_OS") == "macOS"
        and env.get("GITHUB_RUN_ID", "").isdigit()
        and Path.home() == Path("/Users/runner")
        and Path(env.get("RUNNER_TEMP", "")).resolve() == Path("/Users/runner/work/_temp")
        and Path.cwd() == Path(env.get("GITHUB_WORKSPACE", "/")).resolve()
        and Path.cwd().is_relative_to(Path("/Users/runner/work"))
    ):
        raise SystemExit("Requires a disposable GitHub-hosted macOS job")


def processes(binary):
    listing = subprocess.check_output(["/bin/ps", "-axww", "-o", "pid=,comm="], timeout=5)
    return {
        pid.decode()
        for row in listing.splitlines()
        if len(parts := row.split(None, 1)) == 2
        for pid, path in [parts]
        if path == os.fsencode(binary)
    }


def marked(pid, token):
    # Inspect only the process at the launched bundle path. Never print its environment.
    result = subprocess.run(
        ["/bin/ps", "eww", "-p", pid, "-o", "command="], check=False, capture_output=True, timeout=5
    )
    return result.returncode == 0 and token.encode() in result.stdout.split()


class Desktop:
    def __init__(self):
        check_host()
        self.root = Path(tempfile.mkdtemp(prefix="hush-", dir=os.environ["RUNNER_TEMP"]))
        self.command = Path.cwd() / "target/release/hush"
        self.env = {
            name: os.environ[name] for name in ("PATH", "HOME", "USER", "LANG") if name in os.environ
        }
        self.env.update(TMPDIR=str(self.root), HUSH_SESSION=secrets.token_hex(12))
        self._run("apps")

    def _run(self, *args):
        try:
            result = subprocess.run(
                [self.command, *args],
                env=self.env,
                check=False,
                capture_output=True,
                text=True,
                timeout=55 if args[0] == "open" else 25,
            )
        except subprocess.TimeoutExpired:
            raise Blocked(f"{args[0]} timed out") from None
        if result.returncode:
            reason = next(
                (
                    reason
                    for reason in (
                        "is behind a dialog",
                        "the user wants to be asked",
                        "isn't responding",
                        "no open windows",
                        "no windows",
                        "no running app",
                        "no window",
                        "isn't running",
                        "needs Accessibility",
                        "host",
                        "access was turned off",
                    )
                    if reason in result.stderr
                ),
                "failed",
            )
            raise Blocked(f"{args[0]} {reason}")
        return result.stdout

    @contextmanager
    def launch(self, app):
        if not app.is_dir():
            raise Blocked("bundle unavailable")
        bundle = app.resolve()
        with (bundle / "Contents/Info.plist").open("rb") as info:
            name = plistlib.load(info)["CFBundleExecutable"]
        binary = bundle / "Contents/MacOS" / name
        if processes(binary):
            raise SystemExit("Unexpected running target before launch")
        token = "HUSH_TRIAL=" + secrets.token_hex(20)
        pid = None
        try:
            self._run("open", str(bundle), "--new", "--env", token)
            pids = processes(binary)
            if len(pids) != 1 or not marked(pid := next(iter(pids)), token):
                raise Blocked("could not identify process")

            def call(verb, *args):
                if processes(binary) != {pid} or not marked(pid, token):
                    raise Blocked("process changed")
                if verb not in ("observe", "act"):
                    raise Blocked("unsupported command")
                return self._run(verb, pid, *args)

            yield call
        finally:
            pids = processes(binary)
            if pids:
                if not pid or pids != {pid} or not marked(pid, token):
                    raise SystemExit("Cannot identify target. Discard this guest.")
                try:
                    os.kill(int(pid), signal.SIGTERM)
                except ProcessLookupError:
                    pass
                deadline = time.monotonic() + 5
                while processes(binary):
                    if time.monotonic() > deadline:
                        raise SystemExit("Target still running. Discard this guest.")
