import unittest
from unittest.mock import AsyncMock

from hush_voice.board import Job
from hush_voice.buttons import button_request, resolve_button
from hush_voice.driver import Runner


class Buttons(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.outline = 'b1 button "Save"\nb2 button "Discard"'
        self.device = AsyncMock()
        self.runner = Runner(["Editor"], buttons=True, factory=lambda n: self.device)
        self.job = Job(1, "Click the discard button, actually, click save instead.")

    async def review(self):
        self.device.call.return_value = self.outline
        self.assertEqual((await self.runner.turn(self.job))[0], "working")
        self.assertEqual((await self.runner.turn(self.job))[0], "review")
        self.assertEqual(self.job.pending["step"], 'click button "Save"')
        self.device.call.assert_awaited_once_with("observe", app="Editor", full=True, native=True)

    async def test_correction_before_review(self):
        await self.review()
        self.job.approved = True
        self.device.call.side_effect = [self.outline, "# 1/1 steps", "New window"]
        self.assertEqual(await self.runner.turn(self.job), ("done", 'Clicked button "Save"'))
        self.device.call.assert_any_await(
            "act", app="Editor", native=True, steps=['click button "Save"']
        )
        self.assertIsNone(self.job.proof)
        self.assertEqual(len(self.job.steps), 1)

    async def test_recheck_unique_match_before_press(self):
        await self.review()
        self.device.call.return_value += '\nb3 button "Save"'
        self.job.approved = True
        self.assertEqual((await self.runner.turn(self.job))[0], "paused")
        self.assertFalse(self.job.approved)
        self.assertFalse(self.job.steps)
        self.assertEqual(self.device.call.await_count, 2)

    def test_punctuation_around_spoken_corrections(self):
        for goal in ("Press Save, actually. Press Discard instead.",
                     "Press Save. Actually: click Discard, instead!",
                     "Click Save! Actually, select Discard."):
            self.assertEqual(resolve_button(button_request(goal), self.outline),
                             'click button "Discard"')

    def test_no_partial_matches(self):
        for goal in ("Click Save then exit", "Press Save and close", "Do not press Save"):
            self.assertIsNone(button_request(goal))
        for label in ('b1 button "Save As"', 'v2 seen "Save"', 'b1 button "Save" disabled'):
            self.assertIsNone(resolve_button("save", label))

    async def test_interrupt_during_final_read_prevents_click(self):
        await self.review()
        self.job.approved = True

        def interrupt(*args, **kwargs):
            self.job.revision += 1
            return self.outline

        self.device.call.side_effect = interrupt
        self.assertEqual((await self.runner.turn(self.job))[0], "paused")
        self.assertFalse(self.job.steps)
        self.assertEqual(self.device.call.await_count, 2)


class SpokenReview(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from hush_voice.board import Board

        self.device = AsyncMock()
        self.device.call.return_value = 'b1 button "Save"\nb2 button "Discard"'
        self.planner = AsyncMock()
        self.runner = Runner(["Editor"], self.planner, buttons=True, factory=lambda n: self.device)
        self.board = Board(self.runner, lambda e: None)
        self.addAsyncCleanup(self.board.close)

    async def test_resume_speech_retracts_pending_review(self):
        self.board.preview_button("Press Save.")
        first = self.board.jobs[1]
        await first.task
        self.assertEqual(first.state, "review")
        self.board.preview_button("")
        self.board.finish_speech("Press Save, actually press Discard instead.")
        second = self.board.jobs[2]
        await second.task
        self.assertEqual(second.pending["step"], 'click button "Discard"')
        with self.assertRaises(ValueError):
            self.board.submit("approve 1")
        self.assertTrue(all(call.args == ("observe",) for call in self.device.call.await_args_list))
        self.planner.assert_not_called()

    async def test_final_does_not_repeat_an_approved_press(self):
        self.board.preview_button("Please press Save.")
        job = self.board.jobs[1]
        await job.task
        self.device.call.side_effect = ['b1 button "Save"', '# 1/1 steps', 'Done']
        self.board.submit("approve 1")
        await job.task
        self.board.finish_speech("Please press Save.")
        self.assertEqual(job.state, "done")
        self.assertEqual(len(self.board.jobs), 1)
        self.assertEqual(len(job.steps), 1)
        self.planner.assert_not_called()

    async def test_no_planner_or_desktop_for_other_drafts(self):
        for text in ("what is this?", "click Save and close", "resume 2", "approve 1"):
            self.board.preview_button(text)
        self.assertFalse(self.board.jobs)
        self.device.call.assert_not_called()
        self.planner.assert_not_called()

    async def test_withdraw_during_read_removes_the_abandoned_proposal(self):
        async def read(*args, **kwargs):
            self.board.preview_button("")
            return 'b1 button "Save"'

        self.device.call.side_effect = read
        self.board.preview_button("Press Save.")
        job = self.board.jobs[1]
        await job.task
        self.assertFalse(self.board.jobs)
        self.assertEqual(self.device.call.await_count, 1)

    async def test_withdraw_after_dispatch_keeps_the_click_receipt(self):
        async def call(name, **kwargs):
            if name == "act":
                self.board.preview_button("")
                return "# 1/1 steps"
            return 'b1 button "Save"'

        self.device.call.side_effect = call
        self.board.preview_button("Press Save.")
        job = self.board.jobs[1]
        await job.task
        self.board.submit("approve 1")
        await job.task
        self.assertEqual(self.board.jobs[1].state, "done")
        self.assertEqual(len(job.steps), 1)
