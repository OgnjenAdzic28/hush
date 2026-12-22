"""Run one Cua brief through a signed-in Codex app server and a private Hush session."""

import asyncio
import json
from pathlib import Path
import sys

from agent_tools import emit, serve

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "voice"))
from hush_voice.codex import Connection


def content(block):
    if block["type"] == "text":
        return {"type": "inputText", "text": block["text"]}
    if block["type"] == "image":
        return {"type": "inputImage", "imageUrl": f"data:{block['mimeType']};base64,{block['data']}"}
    raise ValueError("Unsupported tool result")


async def run(conn, session, system, prompt, effort):
    model = session.model
    tools = await session.discover()
    await conn.start()
    info = await conn.rpc("thread/start", {
        "ephemeral": True, "model": model, "modelProvider": "openai",
        "allowProviderModelFallback": False, "approvalPolicy": "never",
        "sandbox": "read-only", "environments": [], "baseInstructions": system,
        "dynamicTools": [dict(t, type="function", deferLoading=False) for t in tools], "useSearchMcp": False,
        "config": {"web_search": "disabled", "model_reasoning_effort": effort},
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
        "serviceTierForTurn": "default", "effort": effort,
    }, early)
    turn = result["turn"]["id"]
    answer = ""
    handled = set()
    while True:
        if early:
            event = early.pop(0)
        else:
            line = await conn.process.stdout.readline()
            if not line:
                raise RuntimeError("Codex disconnected")
            event = json.loads(line)
        method, p = event.get("method"), event.get("params", {})
        if method == "model/rerouted":
            raise RuntimeError("Codex switched models")
        if "id" in event:
            if (method != "item/tool/call" or p["threadId"] != thread or p["turnId"] != turn
                    or p["tool"] not in session.tools):
                raise RuntimeError("Unexpected server request")
            # An interrupted delivery must never repeat a write.
            if event["id"] in handled:
                raise RuntimeError("Duplicate tool request")
            handled.add(event["id"])
            reply = await session.call(p["tool"], p["arguments"])
            await conn.write({"id": event["id"], "result": {
                "success": not reply.get("isError"), "contentItems": list(map(content, reply["content"])),
            }})
            session.delivered()
        elif method in ("item/started", "item/completed") and p["turnId"] == turn:
            item = p["item"]
            if item["type"] == "agentMessage" and method == "item/completed":
                answer = item["text"]
            elif (item["type"] == "mcpToolCall" and item.get("server") == "codex"
                  and item.get("tool") in ("list_mcp_resources", "list_mcp_resource_templates")):
                # With all external servers disabled these only enumerate the
                # empty resource catalogue. Count discovery against the cap.
                if method == "item/started":
                    session.count(item["tool"], {})
            elif item["type"] in ("commandExecution", "fileChange", "mcpToolCall", "webSearch",
                                  "collabAgentToolCall", "imageView", "imageGeneration"):
                raise RuntimeError(f"Unexpected built-in tool: {item['type']} {item.get('tool', '')}")
        elif method == "turn/completed" and p["turn"]["id"] == turn:
            if p["turn"]["status"] != "completed":
                raise RuntimeError(str(p["turn"].get("error"))[:240])
            return answer


async def codex(session, system, prompt, effort):
    conn = Connection()
    try:
        return await run(conn, session, system, prompt, effort)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(serve(codex))
