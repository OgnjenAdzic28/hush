"""Bridge a trusted agent executable to the bounded Hush tools over JSON lines."""

import asyncio
import json
import os
import signal

from agent_tools import serve


async def exchange(agent, session, system, prompt):
    async def write(obj):
        agent.stdin.write((json.dumps(obj) + "\n").encode())
        await agent.stdin.drain()

    tools = await session.discover()
    await write({"type": "start", "model": session.model, "system": system,
                 "prompt": prompt, "tools": tools})
    while line := await agent.stdout.readline():
        message = json.loads(line)
        if message.get("model") != session.model:
            raise RuntimeError("Agent did not confirm the requested model")
        if message.get("type") == "finish":
            if not isinstance(message.get("answer"), str) or not message["answer"].strip():
                raise RuntimeError("Missing final answer")
            agent.stdin.close()
            # serve() bounds shutdown with the remaining trial time.
            if await agent.wait():
                raise RuntimeError("Agent exited with an error")
            return message["answer"]
        if message.get("type") != "call":
            raise RuntimeError("Expected a call or finish")
        reply = await session.call(message["tool"], message["arguments"])
        await write({"type": "reply", "result": reply})
        session.delivered()
    raise RuntimeError("Agent disconnected")


async def external(session, system, prompt, executable):
    agent = await asyncio.create_subprocess_exec(executable, stdin=-1, stdout=-1,
                                                 limit=1024 * 1024, start_new_session=True)
    try:
        return await exchange(agent, session, system, prompt)
    finally:
        # A wrapper can exit while its provider child still owns the pipe.
        # The session belongs to this trial, including any such children.
        try:
            os.killpg(agent.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await asyncio.wait_for(agent.communicate(), timeout=3)


if __name__ == "__main__":
    asyncio.run(serve(external))
