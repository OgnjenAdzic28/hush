import asyncio
import unittest
from unittest.mock import AsyncMock, Mock

import numpy as np

from hush_voice.board import Board
from hush_voice.speech import BLOCK, Stream


class Streaming(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.results, self.events = asyncio.Queue(), asyncio.Queue()
        self.decoder = Mock()
        self.decoder.transcribe.side_effect = ["draft", "complete", "next"]
        self.stream = Stream(self.decoder, self.results.put_nowait, self.events.put_nowait)
        self.worker = asyncio.create_task(self.stream.run())

    async def asyncTearDown(self):
        self.worker.cancel()
        await asyncio.gather(self.worker, return_exceptions=True)

    def feed(self, loud, quiet):
        for level in [0.1] * loud + [0.0] * quiet:
            self.stream.push(np.full(BLOCK, level, np.float32))

    async def preview(self):
        self.feed(6, 9)
        self.assertEqual(await asyncio.wait_for(self.events.get(), 2), {"partial": "draft"})
        self.assertTrue(self.results.empty())

    async def test_a_pause_does_not_commit_a_fragment(self):
        await self.preview()
        self.feed(4, 20)
        self.assertEqual(await asyncio.wait_for(self.results.get(), 2), "complete")
        self.assertTrue(self.results.empty())

    async def test_idle_and_click_then_reuse_final(self):
        self.feed(0, 5000)
        self.feed(1, 25)
        self.assertFalse(self.stream.ready.is_set())
        await self.preview()
        self.feed(0, 11)
        self.assertEqual(await asyncio.wait_for(self.results.get(), 2), "draft")
        self.decoder.transcribe.assert_called_once()

    async def test_empty_final_ends_the_draft_without_a_command(self):
        self.decoder.transcribe.side_effect = ["draft", ""]
        await self.preview()
        self.feed(5, 20)
        async with asyncio.timeout(2):
            while (await self.events.get()).get("transcript") != "":
                pass
        self.assertTrue(self.results.empty())

    async def test_activity_tracks_audio_before_decoding_and_clears_on_overflow(self):
        self.stream.activity = True
        self.feed(0, 5000)
        self.feed(1, 25)
        self.feed(3, 0)
        self.assertTrue(self.events.empty())
        self.feed(1, 8)
        self.assertEqual(self.events.get_nowait(), {"speaking": True})
        self.feed(4, 9)
        self.assertEqual(self.events.get_nowait(), {"speaking": False})
        self.feed(4, 0)
        self.assertEqual(self.events.get_nowait(), {"speaking": True})
        self.stream.push(None, broken=True)
        self.assertEqual(self.events.get_nowait(), {"speaking": False})
        self.decoder.transcribe.assert_not_called()

    async def test_broken_turn_cannot_leak_to_next_turn(self):
        await self.preview()
        self.stream.push(None, broken=True)
        events = [self.events.get_nowait() for _ in range(self.events.qsize())]
        self.assertIn({"transcript": ""}, events)
        self.assertTrue(any("error" in event for event in events))
        self.feed(5, 20)
        self.feed(5, 20)
        self.assertEqual(await asyncio.wait_for(self.results.get(), 2), "complete")
        self.assertTrue(self.results.empty())

    async def test_slow_decoder_preserves_order_and_rejects_overload(self):
        for _ in range(4):
            self.feed(6, 20)
        events = [self.events.get_nowait() for _ in range(self.events.qsize())]
        self.assertTrue(any("error" in event for event in events))
        self.assertEqual(events.count({"transcript": ""}), 1)
        self.assertEqual([await asyncio.wait_for(self.results.get(), 2) for _ in range(3)],
                         ["draft", "complete", "next"])


class Conversation(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.runner = Mock()
        self.runner.close = AsyncMock()
        self.runner.in_action.return_value = False
        self.board = Board(self.runner, lambda e: None)

    async def asyncTearDown(self):
        await self.board.close()

    def say(self, text):
        self.board.submit(text, spoken=True)

    async def test_ambiguity_never_changes_another_job(self):
        self.say("Read Notes.")
        self.say("Check Calendar.")
        with self.assertRaisesRegex(ValueError, "Which task"):
            self.say("Actually, use December.")
        self.say("Could you pause the second task please?")
        self.assertEqual([j.state for j in self.board.jobs.values()], ["queued", "paused"])
        self.say("Keep going.")
        self.assertEqual(self.board.jobs[2].state, "queued")
        self.say("Stop the first one.")
        self.say("Wait.")
        self.assertEqual(self.board.jobs[2].state, "paused")

    async def test_correction_discards_pending_approval(self):
        self.say("Change the subject to Monday!")
        job = self.board.jobs[1]
        self.assertEqual(job.goal, "Change the subject to Monday!")
        job.state, job.pending, job.approved = "review", {"step": "click b1"}, True
        with self.assertRaisesRegex(ValueError, "by hand"):
            self.say("Approve task one.")
        self.say("No, I meant Tuesday.")
        self.assertIsNone(job.pending)
        self.assertFalse(job.approved)
        self.assertTrue(job.goal.endswith("Correction: Tuesday"))
        self.assertEqual(len(self.board.jobs), 1)


class EarlyReview(unittest.IsolatedAsyncioTestCase):
    async def test_preview_waits_for_a_pause_and_is_withdrawn_on_speech(self):
        previews, finals, events = [], asyncio.Queue(), asyncio.Queue()
        decoder = Mock(metal=True)
        decoder.transcribe.side_effect = ["Click Save.", "Click Save, actually click Close."]
        stream = Stream(decoder, finals.put_nowait, events.put_nowait, preview=previews.append)
        task = asyncio.create_task(stream.run())
        try:
            loud, quiet = np.ones(BLOCK, np.float32), np.zeros(BLOCK, np.float32)
            for frame in [loud] * 6 + [quiet] * 2:
                stream.push(frame)
            await asyncio.wait_for(events.get(), 2)
            self.assertFalse(previews)
            for _ in range(6):
                stream.push(quiet)
            self.assertFalse(previews, "A quarter-second hesitation is still mid-sentence")
            stream.push(quiet)
            self.assertEqual(previews, ["Click Save."])
            for frame in [loud] * 5 + [quiet] * 2:
                stream.push(frame)
            self.assertEqual(previews, ["Click Save.", ""])
            await asyncio.wait_for(events.get(), 2)
            self.assertTrue(finals.empty())
            for _ in range(18):
                stream.push(quiet)
            self.assertEqual(await asyncio.wait_for(finals.get(), 2), "Click Save, actually click Close.")
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
