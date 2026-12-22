"""Offline conformance tests. Never start a desktop app or a real provider."""

import asyncio
import json
import tempfile
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from agent_tools import Session, enforce_limits
from external_arm import exchange, external


def pipe(messages):
    reader = AsyncMock()
    reader.readline.side_effect = [json.dumps(m).encode() for m in messages] + [b""]
    return SimpleNamespace(stdout=reader, stdin=Mock(drain=AsyncMock()), wait=AsyncMock(return_value=0))


class AgentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.hush = pipe([
            {"id": 1, "result": {"instructions": "Use batches"}},
            {"id": 2, "result": {"tools": [
                {"name": name, "description": name, "inputSchema": {}}
                for name in ("act", "observe", "script")]}},
            {"id": 3, "result": {"content": [{"type": "text", "text": "saved"}]}},
        ])
        self.session = Session(self.hush, "other/model", 1)
        self.call = {"type": "call", "model": "other/model", "tool": "hush_act",
                     "arguments": {"app": "Fake", "steps": ["set t1 A", "set t2 B"]}}
        self.done = {"type": "finish", "model": "other/model", "answer": "DONE"}

    async def drive(self, *messages):
        self.agent = pipe(messages)
        with patch("agent_tools.emit") as self.events:
            return await exchange(self.agent, self.session, "system", "brief")

    async def test_batch_delivered_once_and_reply_returned(self):
        self.assertEqual(await self.drive(self.call, self.done), "DONE")
        start, result = [json.loads(c.args[0]) for c in self.agent.stdin.write.call_args_list]
        self.assertEqual((start["prompt"], start["system"]), ("brief", "system"))
        self.assertEqual([t["name"] for t in start["tools"]], ["hush_act", "hush_observe"])
        self.assertEqual(result["result"]["content"][0]["text"], "saved")
        self.assertEqual(self.session.calls, 1)
        self.assertEqual([c.kwargs["type"] for c in self.events.call_args_list],
                         ["assistant", "tool_reply", "delivered"])
        self.assertNotIn("saved", str(self.events.call_args_list))

    async def test_budget_blocks_second_call_before_hush(self):
        with self.assertRaisesRegex(RuntimeError, "budget"):
            await self.drive(self.call, self.call)
        self.assertEqual(self.hush.stdin.write.call_count, 4)

    async def test_model_switch_refused(self):
        with self.assertRaisesRegex(RuntimeError, "model"):
            await self.drive(dict(self.call, model="fallback"))
        self.assertEqual(self.hush.stdin.write.call_count, 3)

    async def test_script_blocked(self):
        with self.assertRaisesRegex(RuntimeError, "Unexpected"):
            await self.drive(dict(self.call, tool="hush_script"))
        self.assertEqual(self.hush.stdin.write.call_count, 3)

    async def test_no_replay_after_disconnect(self):
        with self.assertRaisesRegex(RuntimeError, "disconnected"):
            await self.drive(self.call)
        self.assertEqual(self.session.calls, 1)
        self.assertEqual(self.session.stage, "agent")

    async def test_bad_wrapper_with_child_holding_pipe(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "wrapper"
            script.write_text("#!/bin/sh\nread -r start\nsleep 30 &\necho '{}'\n")
            script.chmod(0o700)
            with self.assertRaisesRegex(RuntimeError, "model"):
                await asyncio.wait_for(external(self.session, "system", "brief", str(script)), 2)

    def test_limits_are_cumulative(self):
        row = dict(passed=True, turns=45, calls_used=45, duration_ms=360000,
                   timed_out=False, timeout_stage=None, agent_error=False, resources={"tripped": None})
        # One published Claude success reports 46 turns including the
        # final answer. All 45 actual calls must remain eligible.
        limits = {"max_turns": 45, "timeout_s": 360}
        for turns in (45, 46):
            result = dict(row, turns=turns)
            enforce_limits(result, limits, 0)
            self.assertTrue(result["passed"])
        for change in [{"calls_used": 46}, {"duration_ms": 360001},
                       {"turns": None}, {"timeout_stage": "hush"}, {"agent_error": True}]:
            result = dict(row, **change)
            enforce_limits(result, limits, 0)
            self.assertFalse(result["passed"], change)
