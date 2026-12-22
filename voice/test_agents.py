import asyncio
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from hush_voice.agents import Agent, Host, command, detect
from hush_voice.board import Board
from hush_voice.driver import Runner


class Models(unittest.TestCase):
    def test_parent_must_be_unambiguous(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                detect()
            for marker, agent in [("CODEX_THREAD_ID", "codex"), ("CLAUDECODE", "claude"),
                                  ("GEMINI_CLI", "gemini")]:
                with patch.dict(os.environ, {marker: "1"}):
                    self.assertEqual(detect(), agent)
                    argv = command(agent, "example/version")
                    self.assertEqual(argv[argv.index("--model") + 1], "example/version")
                    with self.assertRaises(ValueError):
                        command(agent, "--tools")
            os.environ.update(CLAUDECODE="1", CODEX_THREAD_ID="2")
            with self.assertRaises(ValueError):
                detect()

    def test_codex_follows_only_invoking_thread(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(
            os.environ, {"CODEX_HOME": home, "CODEX_THREAD_ID": "mine"}
        ):
            Path(home, "config.toml").write_text('model = "configured"')
            db = sqlite3.connect(Path(home, "state_5.sqlite"))
            self.addCleanup(db.close)
            db.execute("CREATE TABLE threads (id, model, model_provider)")
            db.execute("INSERT INTO threads VALUES ('other', 'unrelated', 'openai')")
            db.commit()
            self.assertIn("configured", command("codex"))
            db.execute("INSERT INTO threads VALUES ('mine', 'selected', 'openai')")
            db.commit()
            argv = command("codex")
            self.assertIn("selected", argv)
            self.assertIn("--ignore-user-config", argv)
            self.assertIn("read-only", argv)
            self.assertIn("override", command("codex", "override"))
            db.execute("UPDATE threads SET model='changed' WHERE id='mine'")
            db.commit()
            self.assertIn("changed", command("codex"))


class Routing(unittest.IsolatedAsyncioTestCase):
    def start(self, agent):
        self.runner = Runner(["Notes"], agent.plan, conversation=agent.answer,
                             factory=lambda _: AsyncMock())
        self.board = Board(self.runner, lambda _: None)
        self.addAsyncCleanup(self.board.close)

    async def test_same_model_for_plans_and_answers(self):
        self.start(Agent("codex", "selected"))
        with patch("hush_voice.agents.invoke") as send:
            self.board.submit("status", spoken=True)
            send.assert_not_called()
            send.side_effect = [{"reply": "At noon."}, {"ask": "Which field?"}]
            self.board.finish_speech("When do we meet?")
            await self.board.jobs[1].task
            self.board.finish_speech("Edit the title.")
            await self.board.jobs[2].task
            self.assertEqual(self.board.jobs[1].note, "At noon.")
            self.assertEqual(self.board.jobs[2].state, "paused")
            a, b = send.await_args_list
            self.assertIn("selected", a.args[0])
            self.assertEqual(a.args[0], b.args[0])
            self.assertIn('"window": ""', a.args[1])
            self.assertIn("allowed_apps", b.args[1])

    async def test_host_replies_cannot_execute_steps_or_cross_jobs(self):
        queue = asyncio.Queue()
        host = Host(queue.put_nowait)
        self.start(Agent("host", None, host))
        self.board.finish_speech("Where are we?")
        self.board.finish_speech("Open my list.")
        first, second = [await asyncio.wait_for(queue.get(), 2) for _ in range(2)]
        ids = {row["kind"]: row["request"] for row in (first, second)}
        plan = {"app": "Notes", "step": "click b1"}
        msg = json.dumps({"id": ids["answer"], "result": plan})
        host.receive(msg)
        with self.assertRaises(ValueError):
            host.receive(msg)
        await self.board.jobs[1].task
        self.assertEqual(self.board.jobs[1].state, "failed")
        self.board.submit("stop task 2")
        await asyncio.gather(self.board.jobs[2].task, return_exceptions=True)
        with self.assertRaises(ValueError):
            host.receive(json.dumps({"id": ids["plan"], "result": plan}))
        self.assertFalse(host.pending)

    async def test_question_can_request_one_verified_read_without_context(self):
        self.start(Agent("claude", None))
        screen = AsyncMock()
        self.runner.factory = lambda _: screen
        read = {"read": True, "app": "Notes"}
        reply = {"reply": "At noon.", "evidence": "Lunch at noon"}
        with patch("hush_voice.agents.invoke") as send:
            for final, expected in [("Lunch at noon", "done"), ("Lunch at three", "failed")]:
                screen.call.side_effect = ["Lunch at noon", final]
                send.side_effect = [read, reply]
                self.board.finish_speech("When is lunch?")
                job = self.board.jobs[self.board.serial]
                await job.task
                self.assertEqual(job.state, expected)
                self.assertEqual(bool(job.proof), expected == "done")
            self.assertEqual(screen.call.await_count, 4)
            send.side_effect = [{"app": "Mail", "read": True}]
            self.board.finish_speech("What did I miss?")
            await self.board.jobs[3].task
            self.assertEqual(self.board.jobs[3].state, "failed")
            self.assertEqual(screen.call.await_count, 4)
