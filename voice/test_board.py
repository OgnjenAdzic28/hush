import asyncio
import unittest
from hush_voice.board import Board, split_goals, classify
from hush_voice.driver import Runner, local_read, propose
import sys


class Device:
    def __init__(self, n):
        self.number = n
        self.calls = []
        self.closed = False
        self.entered = asyncio.Event()
        self.gate = asyncio.Event()
        self.gate.set()

    async def call(self, name, **args):
        self.calls.append((name, args))
        self.entered.set()
        await self.gate.wait()
        if name == "act":
            return "# 1/1 steps · ok"
        return 't1 field "Name" = "Ada"'

    async def close(self):
        self.closed = True


class Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.events = []
        self.devices = {n: Device(n) for n in range(1, 5)}
        self.plans = []
        self.runner = Runner(
            ["Notes", "Mail"], self.plan, instant=True, factory=self.devices.get
        )
        self.board = Board(self.runner, self.events.append, workers=2)
        self.send = self.board.submit
        self.jobs = self.board.jobs
        self.addAsyncCleanup(self.board.close)

    async def plan(self, job, apps):
        return self.plans.pop(0)

    async def settle(self, n):
        task = self.jobs[n].task
        if task:
            await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 2)
        await asyncio.sleep(0)

    async def test_parallel_and_pause(self):
        self.devices[1].gate.clear()
        self.send("read Notes")
        await asyncio.wait_for(self.devices[1].entered.wait(), 1)
        self.send("Also read Mail")
        await self.settle(2)
        self.assertEqual(self.jobs[2].state, "done")
        self.assertEqual(self.jobs[1].state, "working")
        self.send("pause task one")
        self.devices[1].gate.set()
        await self.settle(1)
        self.assertEqual(self.jobs[1].state, "paused")
        self.send("resume task 1")
        await self.settle(1)
        self.assertEqual(self.jobs[1].state, "done")

    async def test_cancel_queued_and_running(self):
        self.devices[1].gate.clear()
        self.send("read Notes;read Notes;read Mail")
        await asyncio.wait_for(self.devices[1].entered.wait(), 1)
        self.send("stop all")
        self.devices[1].gate.set()
        for n in self.jobs:
            await self.settle(n)
            self.assertEqual(self.jobs[n].state, "stopped")
        self.assertFalse(self.devices[2].calls)
        self.assertFalse(self.devices[3].calls)

    async def test_correction_drops_old_approval(self):
        self.plans = [{"app": "Notes", "step": "click b1"}, {"ask": "Which month?"}]
        self.send("add item")
        await self.settle(1)
        with self.assertRaises(ValueError):
            self.send("approve 1", spoken=True)
        self.send("change task one, use December")
        await self.settle(1)
        self.assertIn("December", self.jobs[1].goal)
        self.assertEqual(self.jobs[1].state, "paused")
        self.assertIsNone(self.jobs[1].pending)
        self.assertFalse(self.devices[1].calls)

    async def test_no_unverified_success(self):
        self.plans = [
            {"app": "Notes", "step": "set t1 Ada"},
            {"app": "Notes", "done": "updated", "evidence": "wrong"},
        ]
        self.send("update the field")
        await self.settle(1)
        self.assertEqual(self.jobs[1].state, "review")
        self.send("approve 1")
        await self.settle(1)
        self.assertEqual(self.jobs[1].state, "paused")
        self.assertEqual(
            [c[0] for c in self.devices[1].calls], ["act", "observe", "observe"]
        )
        self.plans.append({"app": "Notes", "done": "updated", "evidence": "Ada"})
        self.send("resume 1")
        await self.settle(1)
        self.assertEqual(self.jobs[1].state, "done")

    async def test_reject_tool_escalation(self):
        self.plans = [
            {"app": "Notes", "step": "confirm click b1"},
            {"app": "Other", "read": True},
        ]
        self.send("x;y")
        await self.settle(1)
        await self.settle(2)
        self.assertTrue(all(j.state == "failed" for j in self.jobs.values()))
        self.assertFalse(any(d.calls for d in self.devices.values()))

    async def test_arbitrary_planner_process(self):
        self.send("read Mail")
        await self.settle(1)
        p = await propose(
            [
                sys.executable,
                "-c",
                'import sys;assert "read Mail" in sys.stdin.read();print(\'{"ask":"what?"}\')',
            ],
            self.jobs[1],
            ["Mail"],
        )
        self.assertEqual(p, {"ask": "what?"})

    def test_grammar(self):
        self.assertEqual(classify("Stop, task two."), ("stop", 2, ""))
        self.assertEqual(
            split_goals("Open Notes and read. Also, check Mail"),
            ["Open Notes and read", "check Mail"],
        )
        with self.assertRaises(ValueError):
            classify("Actually, cancel it")
        self.assertIsNone(local_read("Read Mail and press Send", ["Mail"]))

    async def test_control_words_in_new_request(self):
        self.assertEqual(classify("Change the subject in Mail")[0], "new")
        self.assertEqual(classify("Pause playback in Music")[0], "new")
        self.plans = [{"app": "Mail", "step": "click b1\x1b[2K"}]
        self.send("Check subject")
        await self.settle(1)
        self.assertEqual(self.jobs[1].state, "failed")
        self.assertFalse(self.devices[1].calls)
