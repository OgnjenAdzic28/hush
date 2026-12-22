"""Run one Cua brief through a signed-in Codex app server and a private Hush session."""

import asyncio
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "voice"))
from hush_voice.codex import Connection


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


async def discover(proc):
    await request(proc, 1, "initialize", {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "hush-bench", "version": "1"},
    })
    await send(proc, {"method": "notifications/initialized"})
    tools = (await request(proc, 2, "tools/list", {}))["tools"]
    allowed = {"apps", "act", "observe", "timeline", "see", "record"}
    # Preserve the server identity. A bare "observe" can look like a
    # different desktop provider to an agent configured to use Hush.
    return {
        "hush_" + t["name"]: dict(type="function", deferLoading=False, name="hush_" + t["name"],
                                  description="Hush. " + t["description"], inputSchema=t["inputSchema"])
        for t in tools if t["name"] in allowed
    }


def content(block):
    if block["type"] == "text":
        return {"type": "inputText", "text": block["text"]}
    if block["type"] == "image":
        return {"type": "inputImage", "imageUrl": f"data:{block['mimeType']};base64,{block['data']}"}
    raise ValueError("Unsupported tool result")


async def run(conn, proc, model, system, prompt, limit):
    tools = await discover(proc)
    await conn.start()
    info = await conn.rpc("thread/start", {
        "ephemeral": True, "model": model, "modelProvider": "openai",
        "allowProviderModelFallback": False, "approvalPolicy": "never",
        "sandbox": "read-only", "environments": [], "baseInstructions": system,
        "dynamicTools": list(tools.values()), "useSearchMcp": False,
        "config": {"web_search": "disabled"},
    })
    if (info["model"] != model or info["modelProvider"] != "openai"
            or not info["thread"]["ephemeral"] or info["sandbox"]["type"] != "readOnly"
            or info["approvalPolicy"] != "never"):
        raise RuntimeError("Unexpected Codex thread configuration")
    thread = info["thread"]["id"]
    emit(type="system", subtype="init", model=info["model"])
    early = []
    result = await conn.rpc("turn/start", {
        "threadId": thread, "input": [{"type": "text", "text": prompt}],
        "serviceTierForTurn": "default",
    }, early)
    turn = result["turn"]["id"]
    calls, answer = 0, ""
    while True:
        event = early.pop(0) if early else json.loads(await conn.process.stdout.readline())
        method, p = event.get("method"), event.get("params", {})
        if method == "model/rerouted":
            raise RuntimeError("Codex switched models")
        if "id" in event:
            if (method != "item/tool/call" or p["threadId"] != thread or p["turnId"] != turn
                    or p["tool"] not in tools):
                raise RuntimeError("Unexpected server request")
            if calls >= limit:
                raise RuntimeError("Tool budget exhausted")
            calls += 1
            name = p["tool"].removeprefix("hush_")
            block = {"type": "tool_use", "name": "mcp__hush__" + name, "input": p["arguments"]}
            emit(type="assistant", message={"model": model, "content": [block]})
            reply = await request(proc, calls + 2, "tools/call",
                                  {"name": name, "arguments": p["arguments"]})
            await conn.write({"id": event["id"], "result": {
                "success": not reply.get("isError"), "contentItems": list(map(content, reply["content"])),
            }})
        elif method in ("item/started", "item/completed") and p["turnId"] == turn:
            item = p["item"]
            if item["type"] == "agentMessage" and method == "item/completed":
                answer = item["text"]
            elif (item["type"] == "mcpToolCall" and item.get("server") == "codex"
                  and item.get("tool") in ("list_mcp_resources", "list_mcp_resource_templates")):
                # With all external servers disabled these only enumerate the
                # empty resource catalogue. Count discovery against the cap.
                if method == "item/started":
                    if calls >= limit:
                        raise RuntimeError("Tool budget exhausted")
                    calls += 1
                    emit(type="assistant", message={"model": model, "content": [
                        {"type": "tool_use", "name": item["tool"], "input": {}},
                    ]})
            elif item["type"] in ("commandExecution", "fileChange", "mcpToolCall", "webSearch",
                                  "collabAgentToolCall", "imageView", "imageGeneration"):
                raise RuntimeError(f"Unexpected built-in tool: {item['type']} {item.get('tool', '')}")
        elif method == "turn/completed" and p["turn"]["id"] == turn:
            if p["turn"]["status"] != "completed":
                raise RuntimeError(str(p["turn"].get("error"))[:240])
            return calls, answer


async def main():
    model, system, config, turns, seconds = sys.argv[1:]
    spec = json.loads(Path(config).read_text())["mcpServers"]["hush"]
    proc = await asyncio.create_subprocess_exec(
        spec["command"], "mcp", stdin=-1, stdout=-1, limit=16*1024*1024,
        env=dict(os.environ, **spec["env"]),
    )
    conn = Connection()
    started = time.monotonic()
    try:
        calls, answer = await asyncio.wait_for(
            run(conn, proc, model, system, sys.stdin.read(), int(turns)), int(seconds))
        emit(type="result", result=answer, num_turns=calls, is_error=False,
             duration_ms=round(1000*(time.monotonic()-started)))
    except Exception as exc:
        emit(type="result", result=f"{type(exc).__name__}: {exc}"[:240], is_error=True,
             duration_ms=round(1000*(time.monotonic()-started)))
        raise SystemExit(1) from None
    finally:
        proc.stdin.close()
        await conn.close()
        try:
            await asyncio.wait_for(proc.wait(), 3)
        except TimeoutError:
            if proc.returncode is None:
                proc.kill()
            await proc.communicate()


if __name__ == "__main__":
    asyncio.run(main())
