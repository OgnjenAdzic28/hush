"""Exercise the benchmark protocol without a model, app or desktop."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import codex_arm as arm


def call(tool="hush_observe", turn="turn"):
    return {"method": "item/tool/call", "id": 42, "params": {
        "threadId": "thread", "turnId": turn, "tool": tool, "arguments": {"app": "Fixture"},
    }}


def item(kind, **fields):
    return {"method": "item/started", "params": {
        "turnId": "turn", "item": {"type": kind, **fields},
    }}


class TestArm(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.info = {
            "model": "gpt-test", "modelProvider": "openai", "approvalPolicy": "never",
            "thread": {"ephemeral": True, "id": "thread"}, "sandbox": {"type": "readOnly"},
        }
        self.conn = AsyncMock()
        self.conn.rpc.side_effect = [self.info, {"turn": {"id": "turn"}}]
        self.pipe = AsyncMock()
        self.conn.process = SimpleNamespace(stdout=self.pipe)
        self.proc = SimpleNamespace(stdin=AsyncMock(), stdout=AsyncMock())
        self.proc.stdin.write = self.writes = unittest.mock.Mock()
        self.proc.stdout.readline.side_effect = [
            json.dumps({"id": 1, "result": {}}),
            json.dumps({"id": 2, "result": {"tools": [
                {"name": name, "description": name, "inputSchema": {}}
                for name in ("observe", "script", "unknown")
            ]}}),
            json.dumps({"id": 3, "result": {"content": [
                {"type": "image", "mimeType": "image/png", "data": "AA=="},
            ]}}),
        ]

    async def drive(self, *events, limit=1):
        self.pipe.readline.side_effect = [json.dumps(e) for e in events] + [
            json.dumps({"method": "turn/completed", "params": {
                "turn": {"id": "turn", "status": "completed"},
            }}),
        ]
        with patch.object(arm, "emit"):
            return await arm.run(self.conn, self.proc, "gpt-test", "system", "brief", limit)

    async def test_private_tools_and_image_reply(self):
        self.assertEqual(await self.drive(call()), (1, ""))
        tools = self.conn.rpc.await_args_list[0].args[1]["dynamicTools"]
        self.assertEqual([t["name"] for t in tools], ["hush_observe"])
        self.assertEqual(json.loads(self.writes.call_args.args[0])["params"]["name"], "observe")
        reply = self.conn.write.await_args.args[0]
        self.assertEqual(reply["id"], 42)
        self.assertEqual(reply["result"]["contentItems"][0]["imageUrl"], "data:image/png;base64,AA==")

    async def test_rejects_script(self):
        with self.assertRaisesRegex(RuntimeError, "server request"):
            await self.drive(call("hush_script"))
        self.assertEqual(self.writes.call_count, 3)  # handshake and list only

    async def test_other_turn(self):
        with self.assertRaisesRegex(RuntimeError, "server request"):
            await self.drive(call(turn="stale"))

    async def test_discovery_spends_budget(self):
        discover = item("mcpToolCall", server="codex", tool="list_mcp_resources")
        with self.assertRaisesRegex(RuntimeError, "budget"):
            await self.drive(discover, call())
        self.assertEqual(self.writes.call_count, 3)

    async def test_external_tool_refused(self):
        with self.assertRaisesRegex(RuntimeError, "built-in"):
            await self.drive(item("mcpToolCall", server="other", tool="list_mcp_resources"))

    async def test_model_fallback_refused(self):
        self.info["model"] = "other"
        with self.assertRaisesRegex(RuntimeError, "configuration"):
            await self.drive(call())

    async def test_model_reroute_refused(self):
        with self.assertRaisesRegex(RuntimeError, "switched"):
            await self.drive({"method": "model/rerouted"}, call())
