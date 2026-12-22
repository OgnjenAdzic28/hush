"""The same restricted Hush session for agents that call tools directly."""

import asyncio
import json
import os
from pathlib import Path
import sys
import time


def emit(**event):
    print(json.dumps(event), flush=True)


async def send(proc, message):
    proc.stdin.write((json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode())
    await proc.stdin.drain()


async def request(proc, seq, method, params):
    await send(proc, dict(id=seq, method=method, params=params))
    while line := await proc.stdout.readline():
        reply = json.loads(line)
        if reply.get("id") == seq:
            if "error" in reply:
                raise RuntimeError(reply["error"]["message"])
            return reply["result"]
    raise RuntimeError("Hush disconnected")


ALLOWED = {"apps", "act", "observe", "timeline", "see", "record"}


class Session:
    def __init__(self, proc, model, limit):
        self.proc = proc
        self.model = model
        self.limit = limit
        self.calls = 0
        self.tools = {}
        self.stage = "initialize"
        self.started = time.monotonic()

    async def discover(self):
        server = await request(self.proc, 1, "initialize", {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "hush-bench", "version": "1"},
        })
        await send(self.proc, {"method": "notifications/initialized"})
        tools = (await request(self.proc, 2, "tools/list", {}))["tools"]
        # Native MCP clients receive server instructions at initialization.
        # Function clients have only the tool descriptions. Keep this out of
        # the benchmark system prompt and task brief.
        guidance = server.get("instructions", "")
        for tool in tools:
            name = tool["name"]
            if name in ALLOWED:
                prefix = guidance if name == "observe" and guidance else "Hush."
                self.tools["hush_" + name] = {
                    "name": "hush_" + name, "description": prefix + " " + tool["description"],
                    "inputSchema": tool["inputSchema"],
                }
        self.stage = "agent"
        return list(self.tools.values())

    def count(self, name, arguments):
        if self.calls >= self.limit:
            raise RuntimeError("Tool budget exhausted")
        self.calls += 1
        block = {"type": "tool_use", "name": name, "input": arguments}
        emit(type="assistant", message={"model": self.model, "content": [block]})

    async def call(self, tool, arguments):
        if tool not in self.tools or not isinstance(arguments, dict):
            raise RuntimeError("Unexpected server request")
        name = tool.removeprefix("hush_")
        self.count("mcp__hush__" + name, arguments)
        self.stage = "hush"
        start = time.monotonic()
        result = await request(self.proc, self.calls + 2, "tools/call",
                               {"name": name, "arguments": arguments})
        # Distinguish app latency from a stalled provider without copying
        # screenshots or window text into another log.
        now = time.monotonic()
        emit(type="tool_reply", call=self.calls, at_ms=round(1000 * (now - self.started)),
             elapsed_ms=round(1000 * (now - start)), error=bool(result.get("isError")),
             parts=[part["type"] for part in result["content"]])
        self.stage = "deliver"
        return result

    def delivered(self):
        emit(type="delivered", call=self.calls)
        self.stage = "agent"


async def serve(run):
    """One deadline for discovery, the agent, every call and the final answer."""
    model, system, config, turns, seconds, option = sys.argv[1:]
    spec = json.loads(Path(config).read_text())["mcpServers"]["hush"]
    prompt = sys.stdin.read()
    started = time.monotonic()
    proc = await asyncio.create_subprocess_exec(
        spec["command"], "mcp", stdin=-1, stdout=-1, limit=16 * 1024 * 1024,
        env=dict(os.environ, **spec["env"]),
    )
    session = Session(proc, model, int(turns))
    try:
        async with asyncio.timeout(int(seconds) - (time.monotonic() - started)):
            answer = await run(session, system, prompt, option)
        emit(type="result", result=answer, num_turns=session.calls, is_error=False,
             duration_ms=round(1000 * (time.monotonic() - started)))
    except Exception as exc:
        emit(type="result", result=f"{type(exc).__name__}: {exc}"[:240],
             is_error=True, num_turns=session.calls, stage=session.stage,
             timed_out=isinstance(exc, TimeoutError),
             duration_ms=round(1000 * (time.monotonic() - started)))
        raise SystemExit(1) from None
    finally:
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), 3)
        except TimeoutError:
            if proc.returncode is None:
                proc.kill()
            await proc.communicate()


def enforce_limits(row: dict, meta: dict, exit_code: int) -> None:
    """Keep each native limit and reject over-budget results across all adapters."""
    row["timed_out"] = (row["timed_out"] or row["timeout_stage"] is not None
                        or (row["duration_ms"] or 0) > meta["timeout_s"] * 1000)
    # Claude enforces --max-turns itself. Its reported num_turns can also
    # count the final text answer, which consumes no tool call.
    row["over_budget"] = row["calls_used"] > meta["max_turns"]
    if (exit_code or row["turns"] is None or row["agent_error"] is not False
            or row["timed_out"] or row["over_budget"]
            or row.get("harness_error") or row["resources"]["tripped"]):
        # A partially completed task may satisfy the app checker even if
        # the model changed or the watchdog interrupted it.
        row["passed"] = False
        row["agent_error"] = True
