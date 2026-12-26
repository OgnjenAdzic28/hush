"""Keep one idle Codex transport. Reuse a thread only for adjacent spoken replies."""

import asyncio
import json
import os
from pathlib import Path
import re
import signal
import tempfile
import tomllib


COMMAND = [
    "codex", "app-server", "--listen", "stdio://",
    "--disable", "shell_tool", "--disable", "hooks",
    "--disable", "apps", "--disable", "plugins",
    "--disable", "memories",
    "-c", 'model_reasoning_effort="low"', "-c", 'web_search="disabled"',
    "-c", "project_doc_max_bytes=0", "-c", "include_skills_instructions=false",
    "-c", "agents.enabled=false", "-c", "include_apps_instructions=false",
]


def launch_command():
    # CLI config merges nested tables. An empty mcp_servers table leaves
    # the user's integrations active, so disable each server by name.
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    args = COMMAND.copy()
    try:
        with (home / "config.toml").open("rb") as f:
            servers = tomllib.load(f).get("mcp_servers", {})
    except FileNotFoundError:
        servers = {}
    for name in servers:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            raise ValueError("Cannot isolate Codex tools. Use a Voice host.")
        args.extend(["-c", f"mcp_servers.{name}.enabled=false"])
    return args


class Connection:
    def __init__(self):
        self.process = None
        self.directory = None
        self.seq = 0
        self.thread = None
        self.continuation = None
        self.turns = 0

    async def start(self):
        self.directory = tempfile.TemporaryDirectory(prefix="hush-voice-")
        env = os.environ.copy()
        env.pop("CODEX_THREAD_ID", None)
        env.pop("CODEX_SESSION_ID", None)
        command = await asyncio.to_thread(launch_command)
        self.process = await asyncio.create_subprocess_exec(
            *command, stdin=-1, stdout=-1, stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True, cwd=self.directory.name, env=env, limit=4 * 1024 * 1024,
        )
        await self.rpc("initialize", {
            "clientInfo": {"name": "hush_voice", "title": "Hush Voice", "version": "1"},
            "capabilities": {"experimentalApi": True},
        })
        await self.write({"method": "initialized"})
        config = (await self.rpc("config/read", {}))["config"]
        disabled = ("apps", "hooks", "memories", "plugins", "shell_tool")
        if (any(config.get("features", {}).get(k) is not False for k in disabled)
                or any(s.get("enabled") is not False for s in config.get("mcp_servers", {}).values())):
            raise ValueError("Codex tools are enabled. Use an isolated Voice host.")

    async def write(self, message):
        pipe = self.process.stdin
        pipe.write((json.dumps(message) + "\n").encode())
        await pipe.drain()

    async def read(self):
        line = await self.process.stdout.readline()
        if not line:
            raise ValueError("Codex disconnected. Check your CLI version and sign-in.")
        event = json.loads(line)
        if "method" in event and "id" in event:
            raise ValueError("Voice rejected an unexpected Codex tool or approval request.")
        if event.get("method") == "model/rerouted":
            raise ValueError("Codex changed models. Check the selected model.")
        return event

    async def rpc(self, method, params, early=None):
        self.seq += 1
        await self.write({"id": self.seq, "method": method, "params": params})
        while True:
            event = await self.read()
            if "id" not in event:
                if early is not None and event.get("method") in ("item/completed", "turn/completed"):
                    early.append(event)
                continue
            if event["id"] != self.seq:
                raise ValueError("Mismatched Codex response")
            if "error" in event:
                raise ValueError(f"Codex {method}: " + str(event["error"]["message"])[:160])
            return event["result"]

    async def new_thread(self, model):
        if self.thread:
            await self.rpc("thread/unsubscribe", {"threadId": self.thread})
        info = await self.rpc("thread/start", {
            "ephemeral": True, "model": model, "modelProvider": "openai",
            "allowProviderModelFallback": False, "approvalPolicy": "never",
            "sandbox": "read-only", "environments": [],
            "baseInstructions": "Return only the requested JSON. Do not use tools.",
        })
        if (info["modelProvider"] != "openai" or (model and info["model"] != model)
                or not info["thread"]["ephemeral"] or info["sandbox"]["type"] != "readOnly"
                or info["approvalPolicy"] != "never"):
            raise ValueError("Codex did not accept the selected model or read-only settings.")
        self.thread = info["thread"]["id"]
        self.turns = 0

    async def ask(self, model, prompt, dialogue=None):
        if self.process is None:
            await self.start()
        # Only reuse a conversation when the board accepted our last reply,
        # with uninterrupted history, the same window text and the same model.
        if (not dialogue or not dialogue["history"] or self.turns >= 5 or
                self.continuation != (model, dialogue["window"], dialogue["history"])):
            await self.new_thread(model)
        self.continuation = None
        thread = self.thread
        early = []
        result = await self.rpc("turn/start", {
            "threadId": thread, "input": [{"type": "text", "text": prompt}],
            "serviceTierForTurn": "default",
        }, early)
        turn = result["turn"]["id"]
        text = None
        while True:
            event = early.pop(0) if early else await self.read()
            params = event.get("params", {})
            if params.get("threadId") != thread:
                continue
            if event["method"] == "item/completed" and params["turnId"] == turn:
                item = params["item"]
                if item["type"] == "agentMessage" and item.get("phase") != "commentary":
                    text = item["text"]
            if event["method"] == "turn/completed" and params["turn"]["id"] == turn:
                if params["turn"]["status"] != "completed" or not text:
                    raise ValueError("Codex did not complete the voice request.")
                break
        raw = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
        answer = json.loads(raw)
        self.turns += 1
        if (dialogue and isinstance(answer, dict) and set(answer) == {"reply"}
                and isinstance(answer["reply"], str) and len(answer["reply"]) <= 700
                and len(dialogue["question"]) <= 500):
            pair = {"question": dialogue["question"], "answer": answer["reply"].strip()}
            history = [*dialogue["history"], pair][-4:]
            self.continuation = (model, dialogue["window"], history)
        else:
            await self.rpc("thread/unsubscribe", {"threadId": thread})
            self.thread = None
        return answer

    async def close(self):
        if self.process and self.process.returncode is None:
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await self.process.communicate()
        if self.directory:
            self.directory.cleanup()


class Codex:
    idle_seconds = 30

    def __init__(self):
        self.idle = None
        self.timer = None
        self.closing = set()

    def expire(self):
        self.timer = None
        if self.idle:
            task = asyncio.create_task(self.idle.close())
            self.closing.add(task)
            task.add_done_callback(self.closing.discard)
            self.idle = None

    async def prepare(self):
        """Open the local connection during speech. Sends no request to the model."""
        if self.idle or self.closing:
            return
        connection = Connection()
        try:
            await connection.start()
            if self.idle is None:
                self.keep(connection)
                connection = None
        finally:
            if connection:
                await connection.close()

    def keep(self, connection):
        self.idle = connection
        self.timer = asyncio.get_running_loop().call_later(self.idle_seconds, self.expire)

    async def send(self, model, prompt, dialogue=None):
        # No shared reader. Parallel jobs borrow independent processes, so
        # cancelling one can tear down its whole process group without a retry.
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if self.idle and self.idle.process.returncode is not None:
            self.expire()
        connection, self.idle = self.idle or Connection(), None
        try:
            async with asyncio.timeout(100):
                result = await connection.ask(model, prompt, dialogue)
            if self.idle is None:
                self.keep(connection)
                connection = None
            return result
        finally:
            if connection:
                await connection.close()

    async def close(self):
        if self.timer:
            self.timer.cancel()
        self.expire()
        await asyncio.gather(*self.closing)
