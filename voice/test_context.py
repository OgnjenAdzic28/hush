import asyncio
import contextlib
import io
import unittest
from unittest.mock import AsyncMock

from hush_voice.__main__ import addressed, display
from hush_voice.board import Board, Job
from hush_voice.driver import Runner


class Context(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.device = AsyncMock()
        self.planner = AsyncMock()
        self.runner = Runner(["Calendar"], self.planner, context=True, buttons=True,
                             factory=lambda n: self.device)
        self.board = Board(self.runner, lambda event: None)
        self.addAsyncCleanup(self.board.close)

    async def settle(self, index):
        job = self.board.jobs[index]
        await asyncio.wait_for(job.task, 2)
        return job

    async def test_follow_up_reads_fresh_window_before_planning(self):
        self.device.call.return_value = "Monday 9"
        self.planner.return_value = {"app": "Calendar", "done": "9", "evidence": "Monday 9"}
        self.board.submit("What time on Monday?", spoken=True)
        first = await self.settle(1)
        self.assertEqual(first.state, "done")
        self.planner.assert_awaited_once()
        self.device.call.return_value = "Tuesday 4"
        self.planner.return_value = {"app": "Calendar", "done": "4", "evidence": "Tuesday 4"}
        self.board.submit("What about Tuesday?", spoken=True)
        second = await self.settle(2)
        self.assertEqual(second.previous_question, first.goal)
        self.assertEqual(second.history[0]["outline"], "Tuesday 4")
        self.assertEqual(second.state, "done")
        self.device.call.return_value = "Wednesday 11"
        self.planner.return_value = {"app": "Calendar", "done": "11", "evidence": "Wednesday 11"}
        self.board.submit("And what about Wednesday?", spoken=True)
        third = await self.settle(3)
        self.assertEqual(third.previous_question, first.goal)
        self.assertEqual(third.history[0]["outline"], "Wednesday 11")
        self.assertEqual(third.state, "done")
        self.assertEqual(self.planner.await_count, 3)

    async def test_no_action_or_assumption_for_ambiguous_follow_up(self):
        with self.assertRaisesRegex(ValueError, "full question"):
            self.board.submit("What about tomorrow?", spoken=True)
        self.device.call.assert_not_called()
        job = Job(1, "What about Friday?", previous_question="What about Monday?")
        self.device.call.return_value = "Friday 1"
        self.planner.return_value = {"app": "Calendar", "step": "click b1"}
        self.assertEqual((await self.runner.turn(job))[0], "working")
        self.assertEqual((await self.runner.turn(job))[0], "paused")
        self.assertIsNone(job.pending)
        self.device.call.assert_awaited_once()

    async def test_resume_refreshes_button_instead_of_reusing_stale_read(self):
        self.device.call.return_value = "Loading"
        self.board.submit("Click Done")
        job = await self.settle(1)
        self.assertEqual(job.state, "paused")
        self.device.call.return_value = 'b3 button "Done"'
        self.board.submit("Keep going", spoken=True)
        self.assertEqual((await self.settle(1)).state, "review")
        self.assertEqual(job.pending["step"], 'click button "Done"')
        self.planner.assert_not_called()

    async def test_disabled_or_ambiguous_context_does_not_read(self):
        for runner in (Runner(["Calendar"], self.planner, factory=lambda n: self.device),
                       Runner(["Calendar", "Mail"], self.planner, context=True,
                              factory=lambda n: self.device)):
            self.planner.return_value = {"ask": "Which window?"}
            self.assertEqual((await runner.turn(Job(1, "Check")))[0], "paused")
            self.device.call.assert_not_called()

    def test_require_the_whole_wake_phrase_before_a_command(self):
        phrase = "Hush Voice"
        for words in ("Hush", "Hush, read this", "Hush voices, read this",
                      "Voice, read this", "Ask Hush Voice to read this"):
            self.assertIsNone(addressed(words, phrase), words)
        self.assertEqual(addressed("HUSH. Voice!", phrase), "")
        self.assertEqual(addressed("Hush   Voice, Set Title to A  B", phrase), "Set Title to A  B")
        self.assertIsNone(addressed("Read this", "  "))
        self.assertEqual(addressed("Read this", ""), "Read this")

    def test_wake_filter_and_terminal(self):
        self.assertIsNone(addressed("Well, Hush, read this", "Hush"))
        self.assertEqual(addressed("Hush, read this", "hush"), "read this")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            display({"partial": "do not show"})
            display({"partial": ""})
        self.assertEqual(out.getvalue(), "")
