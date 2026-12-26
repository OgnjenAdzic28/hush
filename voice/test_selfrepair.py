import asyncio
import unittest

from hush_voice.board import Board
from hush_voice.driver import Runner
from hush_voice.edits import edit_request
from test_edits import Desktop


class SpeechRepair(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.desktop = Desktop()
        self.board = Board(Runner(["LibreOffice", "TextEdit"], automatic=True,
                                  factory=lambda _: self.desktop), lambda _: None)
        self.addAsyncCleanup(self.board.close)

    async def finish(self, words):
        self.board.finish_speech(words)
        async with asyncio.timeout(2):
            while tasks := [j.task for j in self.board.jobs.values() if j.task]:
                await asyncio.gather(*tasks)
                await asyncio.sleep(0)

    async def test_one_changed_number_keeps_the_label_and_old_value(self):
        for cue, value in (("sorry,", "24"), ("no", "25"), ("I mean", "26"),
                           ("actually", "27"), ("make that", "28"), ("no, I meant", "29")):
            old = self.desktop.capacity
            words = f"Change capacity from {old} to 15, {cue} {value}."
            self.assertIsNone(edit_request(words))  # Never run the correction from a draft.
            await self.finish(words)
            self.assertEqual(self.desktop.capacity, value)
        self.assertEqual(len(self.desktop.acts), 6)
        await self.finish("Change capacity from 18 to 30 sorry 45.")
        self.assertEqual(self.desktop.capacity, "29")

    async def test_stop_before_planning_a_cancelled_or_ambiguous_edit(self):
        async def unexpected(*_):
            self.fail("A withdrawn request reached the planner")

        self.board.runner.planner = unexpected
        for words in (
            "Set room to never mind", "Change room to scratch that.",
            "Set room to cancel that", "Set room to undo that", "Set room to no, wait",
            "Set room to don't do it", "Set room to do not do that",
            "Set room to Hall A never mind", "Set room to Hall B no wait",
            "Set room to Hall B, sorry, Hall C", "Set capacity to 15 sorry",
            "Set capacity to 15 no 50 or 60", "Set capacity to 5 no 10 no 20",
            "Set capacity to 5 no 15 and send", "Set capacity to 15% sorry 20%",
            "Set capacity to 15 actually change room to 25", "Set capacity to 15. Cancel that.",
            "Set password to 15 sorry 50", "Set capacity to 15 I meant 20 if possible",
            "Set capacity to 30 stop", "Set room to Hall A, cancel", "Set room to Hall A. Wait.",
        ):
            with self.subTest(words=words), self.assertRaises(ValueError):
                self.assertIsNone(edit_request(words))
                self.board.finish_speech(words)
        self.assertFalse(self.board.jobs)
        self.assertFalse(self.desktop.acts)

    async def test_a_cancelled_partial_restores_the_original(self):
        self.board.partial("Change capacity to 30")
        self.board.partial("Change capacity to 30 and also")
        async with asyncio.timeout(2):
            while self.desktop.capacity != "30":
                await asyncio.sleep(0)
        with self.assertRaises(ValueError):
            self.board.finish_speech("Change capacity to 30, never mind.")
        await self.board.jobs[1].task
        self.assertEqual(self.desktop.capacity, "18")
        self.assertEqual(self.board.jobs[1].state, "stopped")

    async def test_keep_a_correction_inside_its_own_clause(self):
        await self.finish("Set room to Hall A and also change capacity to 20. No. 40.")
        self.assertEqual((self.desktop.room, self.desktop.capacity), ("Hall A", "40"))
        self.assertEqual(len(self.desktop.acts), 2)

    async def test_a_different_final_after_an_early_write(self):
        self.board.partial("Change capacity to 30")
        self.board.partial("Change capacity to 30 and also")
        async with asyncio.timeout(2):
            while self.desktop.capacity != "30":
                await asyncio.sleep(0)
        await self.finish("Change capacity to 30, sorry, 50.")
        self.assertEqual(self.desktop.capacity, "50")
        self.assertEqual([a[1] for a in self.desktop.acts], [
            'set field "B3" "30"', 'set field "B3" "18"', 'set field "B3" "50"'])

    async def test_keep_ordinary_words_in_a_literal_value(self):
        for value in ("No Country for Old Men", "Not started", "Sorry for the delay",
                      "Do not disturb", "say I'm not coming", "stop by the pharmacy",
                      "Bus stop", "Please wait", "Can't wait", "Hold On", "Done. Not urgent",
                      "Cancel", "Wait", "Pit stop", "Tap Cancel", "Route 12 bus stop"):
            with self.subTest(value=value):
                await self.finish("Set room to " + value)
                self.assertEqual(self.desktop.room, value)

    async def test_unclear_text_repair_is_not_written_as_a_literal(self):
        await self.finish("Set room to Hall B sorry Hall C")
        self.assertFalse(self.desktop.acts)
        self.assertEqual(self.board.jobs[1].state, "paused")
