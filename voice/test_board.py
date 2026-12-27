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
        self.assertNotIn("act", [c[0] for c in self.devices[1].calls])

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
            [c[0] for c in self.devices[1].calls], ["observe", "observe", "act", "observe", "observe"]
        )
        self.plans.append({"app": "Notes", "done": "updated", "evidence": "Ada"})
        self.send("resume 1")
        await self.settle(1)
        self.assertEqual(self.jobs[1].state, "done")

    async def test_planner_can_use_the_full_result_but_done_still_reads_again(self):
        from unittest.mock import AsyncMock

        start = '# Notes · window "Draft" 600x400\nt1 field "Name" = "Bob"'
        changed = start.replace("Bob", "Ada")
        receipt = "# 1/1 steps · 0.06 s · settled in 34 ms\n" + changed
        device = self.devices[1]
        # Someone changed the name again while the planner was thinking.
        device.call = AsyncMock(side_effect=[start, start, receipt, start, start])
        self.plans = [
            {"app": "Notes", "step": "set t1 Ada"},
            {"app": "Notes", "done": "updated", "evidence": 't1 field "Name" = "Ada"'},
        ]
        self.send("Rename the draft")
        await self.settle(1)
        self.assertEqual(self.jobs[1].state, "review")
        self.send("approve 1")
        await self.settle(1)
        self.assertEqual(self.jobs[1].state, "paused")
        self.assertEqual(self.jobs[1].history[-2]["outline"], changed)
        calls = device.call.await_args_list
        self.assertEqual([c.args[0] for c in calls], ["observe", "observe", "act", "observe"])
        self.assertTrue(calls[2].kwargs.get("full"))

    async def test_new_window_after_reused_result_needs_review_again(self):
        from unittest.mock import AsyncMock

        start = '# Notes · window "Draft" 600x400\nt1 field "Name" = "Bob"'
        changed = start.replace("Bob", "Ada")
        receipt = "# 1/1 steps · 0.06 s · settled in 34 ms\n" + changed
        device = self.devices[1]
        device.call = AsyncMock(side_effect=[start, start, receipt, changed.replace("Draft", "New")])
        self.plans = [
            {"app": "Notes", "step": "set t1 Ada"},
            {"app": "Notes", "step": "set t1 Bea"},
        ]
        self.send("Rename the draft twice")
        await self.settle(1)
        for _ in range(2):
            self.assertEqual(self.jobs[1].state, "review")
            self.send("approve 1")
            await self.settle(1)
        self.assertEqual(self.jobs[1].state, "review")
        self.assertEqual(self.jobs[1].card[0], "New")
        self.assertEqual([c.args[0] for c in device.call.await_args_list],
                         ["observe", "observe", "act", "observe"])

    async def test_unusable_action_results_get_an_independent_read(self):
        from unittest.mock import AsyncMock

        start = '# Notes · window "Draft" 600x400\nt1 field "Name" = "Bob"'
        changed = start.replace("Bob", "Ada")
        header = "# 1/1 steps · 0.06 s · settled in 34 ms\n"
        for i, receipt in enumerate([
            header + changed.replace("Draft", "Other"),
            header + changed + '\n# Previous views (no longer active)\n' + start,
            header.replace("settled in 34 ms", "still busy") + changed,
            header + '# no visible change\n' + start,
        ], 1):
            device = self.devices[i]
            device.call = AsyncMock(side_effect=[start, start, receipt, changed, changed])
            self.plans = [
                {"app": "Notes", "window": "Draft", "step": "set t1 Ada"},
                {"app": "Notes", "window": "Draft", "done": "updated", "evidence": "Ada"},
            ]
            self.send("Rename the draft")
            await self.settle(i)
            self.send(f"approve {i}")
            await self.settle(i)
            self.assertEqual(self.jobs[i].state, "done")
            self.assertEqual(self.jobs[i].history[-2]["outline"], changed)
            self.assertEqual(device.call.await_count, 5)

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

    async def test_workflow_replays_without_planner_but_requires_review(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from hush_voice.workflows import Workflows

        with TemporaryDirectory() as root:
            self.runner.workflows = Workflows(Path(root))
            self.plans = [
                {"app": "Notes", "step": 'set field "Name" "Ada"'},
                {"app": "Notes", "done": "Updated", "evidence": "Ada"},
            ]
            self.send("name this Ada")
            await self.settle(1)
            self.send("approve 1")
            await self.settle(1)
            with self.assertRaises(ValueError):
                self.board.submit("/save 1 demo", spoken=True)
            with self.assertRaises(ValueError):
                self.send("/save 1 ../demo")
            self.send("/save 1 demo")
            self.runner.planner = None
            self.send("Run workflow demo.")
            await self.settle(2)
            self.assertEqual(self.jobs[2].state, "review")
            self.assertNotIn("act", [c[0] for c in self.devices[2].calls])
            self.send("approve 2")
            await self.settle(2)
            self.assertEqual(self.jobs[2].state, "done")
            self.assertEqual(self.devices[2].calls, self.devices[1].calls)
            self.runner.apps = ["Mail"]
            self.send("run workflow demo")
            await self.settle(3)
            self.assertEqual(self.jobs[3].state, "failed")
            self.assertFalse(self.devices[3].calls)

    def test_ambiguous_control_never_starts_another_task(self):
        for phrase in ["Stop that", "pause it", "resume this one"]:
            with self.assertRaises(ValueError):
                self.send(phrase)
        self.assertFalse(self.jobs)

    def test_workflows_only_reuse_named_targets(self):
        from hush_voice.workflows import unstable

        for step in [
            "click 120, 48",
            "select b7",
            'set field[1] "hello"',
            'drag button "Q4 Report" to -10.5,2',
            "scroll 10,20 up 2",
        ]:
            self.assertTrue(unstable(step), step)
        for step in [
            'click button "Q4 Report"',
            'set field "Seat" "B12"',
            'type field "Amount" "1,000"',
        ]:
            self.assertFalse(unstable(step), step)

    async def test_all_edited_fields_must_still_match_after_planning(self):
        from unittest.mock import AsyncMock

        name = 't1 field "Name" = "Ada"'
        price = 't2 field "Amount" = "10"'
        for i, current in enumerate(
            [
                name + "\n  " + price,
                name.replace("Ada", "Bob") + "\n" + price,
                name + "\n" + price.replace("10", "100"),
            ],
            1,
        ):
            self.devices[i].call = AsyncMock(return_value=current)
            self.plans.append(
                {
                    "app": "Notes",
                    "done": "Edited",
                    "evidence": price,
                    "verified_fields": [name, price],
                }
            )
            self.send("Update both fields")
            await self.settle(i)
            self.assertEqual(self.jobs[i].state, "done" if i == 1 else "paused")
