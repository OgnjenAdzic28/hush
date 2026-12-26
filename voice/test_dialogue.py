import asyncio
import time
import json
import unittest
from unittest.mock import AsyncMock, Mock, patch

from hush_voice.board import Board
from hush_voice.dialogue import likely_wording, question, window_text
from hush_voice.driver import Runner
from hush_voice.speech import BLOCK, Stream


class Conversation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.screen = AsyncMock()
        self.planner = AsyncMock()
        self.runner = Runner(["Diary"], self.planner, context=True, buttons=True,
                             conversation="/answer", factory=lambda _: self.screen)
        self.board = Board(self.runner, lambda e: None, workers=2)
        self.invoke = self.enterContext(patch("hush_voice.driver.invoke"))
        self.invoke.return_value = {"reply": "Thursday at three."}
        self.addAsyncCleanup(self.board.close)

    async def ask(self, text):
        self.board.finish_speech(text)
        job = self.board.jobs[self.board.serial]
        await asyncio.wait_for(job.task, 2)
        return job

    def payload(self):
        return json.loads(self.invoke.await_args.args[1])

    async def test_scoped_history_fresh_context_and_corrections(self):
        self.screen.call.return_value = 't7 field "Thursday" = "Thursday"'
        self.assertEqual((await self.ask("When do we meet?")).state, "done")
        self.assertEqual(self.payload()["window"], "Thursday")
        self.assertEqual(self.payload()["history"], [])
        self.screen.call.return_value = 't2 field "Date" = "Friday"'
        job = await self.ask("Actually, who else will be there?")
        self.assertEqual(self.payload()["window"], "Date: Friday")
        self.assertEqual(self.payload()["history"], [
            {"question": "When do we meet?", "answer": "Thursday at three."}
        ])
        self.assertFalse(job.describe()["verified"])
        self.planner.assert_not_called()
        for i in range(5):
            await self.ask(f"What about item {i}?")
        self.assertEqual(len(self.payload()["history"]), 4)
        self.assertEqual(self.payload()["history"][0]["question"], "What about item 0?")
        self.assertTrue(all(c.args == ("observe",) for c in self.screen.call.await_args_list))

    async def test_chat_is_independent_and_does_not_fall_back_to_an_agent(self):
        self.runner.context = False
        for result in ({"reply": "No", "step": "click b1"}, {"reply": "t5"}, {"error": "Offline"}):
            self.invoke.return_value = result
            job = await self.ask("Can you turn this into a note? Don't send it.")
            self.assertEqual(job.state, "failed")
            self.assertIsNone(job.pending)
            self.assertEqual(self.payload()["history"], [])
            self.assertEqual(self.payload()["window"], "")
        self.screen.call.assert_not_called()
        self.planner.assert_not_called()

    async def test_waiting_follow_up_does_not_block_desktop_work(self):
        self.runner.context = False
        started, release = asyncio.Event(), asyncio.Event()

        async def respond(*args):
            started.set()
            await release.wait()
            return {"reply": "Last month."}

        self.invoke.side_effect = respond
        self.board.finish_speech("When was that?")
        await asyncio.wait_for(started.wait(), 2)
        self.board.finish_speech("And where was it?")
        self.screen.call.return_value = 'b2 button "Options"'
        command = await self.ask("Could you click Options?")
        self.assertEqual(command.state, "review")
        self.assertEqual(self.invoke.await_count, 1)
        release.set()
        await asyncio.wait_for(self.board.jobs[2].task, 2)
        self.assertEqual(self.payload()["history"][0]["answer"], "Last month.")
        self.assertEqual(command.state, "review")
        self.planner.assert_not_called()

    async def test_cancel_during_read_discards_context_and_never_invokes_model(self):
        started = asyncio.Event()

        async def observe(*args, **kwargs):
            started.set()
            await asyncio.Event().wait()

        self.screen.call.side_effect = observe
        self.board.finish_speech("What's next?")
        job = self.board.jobs[1]
        await asyncio.wait_for(started.wait(), 2)
        self.board.submit("stop 1")
        await asyncio.gather(job.task, return_exceptions=True)
        await self.runner.close()
        self.screen.close.assert_awaited_once()
        self.assertEqual(job.state, "stopped")
        self.invoke.assert_not_called()

    async def test_question_alongside_a_separate_task(self):
        self.runner.context = False
        self.planner.return_value = {"ask": "Which tab?"}
        self.board.finish_speech("What does that mean? Also open the notes.")
        await asyncio.gather(*(job.task for job in self.board.jobs.values()))
        self.assertEqual(self.payload()["question"], "What does that mean")
        self.planner.assert_awaited_once()
        self.assertEqual(self.planner.await_args.args[0].goal, "open the notes.")

    async def test_no_speech_or_provisional_text_reaches_either_backend(self):
        import numpy as np
        speech = Mock()
        stream = Stream(speech, self.board.finish_speech, lambda _: None,
                        preview=self.board.preview_button)
        worker = asyncio.create_task(stream.run())
        try:
            for _ in range(100):
                stream.push(np.zeros(BLOCK, dtype=np.float32))
                await asyncio.sleep(0)
            self.board.preview_button("Where are we?")
            self.board.preview_button("")
            self.assertFalse(self.board.jobs)
            speech.transcribe.assert_not_called()
            self.invoke.assert_not_called()
            self.planner.assert_not_called()
            self.screen.call.assert_not_called()
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)

    async def test_typed_tasks_stay_with_planner_and_refs_do_not_verify(self):
        self.screen.call.return_value = 't3 field "Hours"'
        self.planner.return_value = {"app": "Diary", "done": "Finished", "evidence": "t3"}
        self.board.submit("What are the hours?")
        await self.board.jobs[1].task
        self.assertEqual(self.board.jobs[1].state, "paused")
        self.invoke.assert_not_called()

    def test_nearby_words_only_with_a_unique_visible_match(self):
        text = "Where is the course plane?"
        self.assertEqual(likely_wording(text, "Course plan"), "Where is the course plan?")
        self.assertEqual(likely_wording(text, "Course plan\nCourse plane"), text)
        self.assertEqual(likely_wording(text, "Flight plan"), text)
        for command in ("Could you open my notes?", "Find the letter from Jo, who sent it.",
                        "Do a search for trains", "Add a call, which is on Thursday.",
                        "Rewrite the subject to April", "Compose an email to Jamie"):
            self.assertFalse(question(command), command)
        self.assertFalse(question("Click Submit. What happened?"))
        self.assertTrue(question("Do the meetings overlap?"))
        self.assertTrue(question("Okay, could you give me a shorter version?"))
        self.assertEqual(window_text('# focus b1\nb1 button "Print"'), "Print")

    async def test_polite_revision_replaces_pending_step_without_approving_it(self):
        self.runner.context = False
        self.screen.call.return_value = 'b1 button "Monday"'
        self.planner.return_value = {"app": "Diary", "step": "click b1"}
        task = await self.ask("Open the Monday file.")
        self.assertEqual(task.state, "review")
        self.planner.return_value = {"ask": "Which folder?"}
        for words in ("Actually, can you do it on Friday?", "Actually, what about the April file?"):
            self.board.finish_speech(words)
            self.assertIsNone(task.pending)
            self.assertFalse(task.approved)
            await task.task
            self.assertEqual(task.state, "paused")
            self.assertIn(words.split(", ")[1][:-1], task.goal)
        self.assertEqual(self.board.serial, 1)
        self.invoke.assert_not_called()
        self.assertTrue(all(c.args == ("observe",) for c in self.screen.call.await_args_list))

    async def test_task_choice_applies_only_the_held_correction(self):
        self.runner.context = False
        self.planner.return_value = {"ask": "Which folder?"}
        a = await self.ask("Open the plans")
        b = await self.ask("Find the photos")
        with self.assertRaisesRegex(ValueError, "task 1, task 2"):
            self.board.finish_speech("Actually, could you do that tomorrow?")
        self.assertEqual((a.revision, b.revision), (0, 0))
        self.board.finish_speech("Task two, please.")
        await b.task
        self.assertEqual((a.revision, b.revision), (0, 1))
        self.assertTrue(b.goal.endswith("Correction: could you do that tomorrow"))
        with self.assertRaises(ValueError):
            self.board.finish_speech("Task one.")
        self.invoke.assert_not_called()

    async def test_no_replay_after_expiry_or_task_progress(self):
        self.runner.context = False
        self.planner.return_value = {"ask": "Where?"}
        a = await self.ask("Open the notes")
        b = await self.ask("Find the receipts")
        for reason in ("expired", "changed", "interrupted"):
            with self.assertRaisesRegex(ValueError, "Which task"):
                self.board.finish_speech("I meant the other folder.")
            if reason == "changed":
                b.steps.append({"step": "click b1"})
            if reason == "interrupted":
                self.board.submit("status")
            with patch("hush_voice.conversation.time.monotonic",
                       return_value=time.monotonic() + (35 if reason == "expired" else 0)):
                with self.assertRaises(ValueError):
                    self.board.finish_speech("Task two.")
        self.assertEqual((a.revision, b.revision), (0, 0))

    async def test_answer_and_task_can_both_be_corrected_without_guessing(self):
        self.runner.context = False
        self.planner.return_value = {"ask": "Which one?"}
        a = await self.ask("Find my notes")
        await self.ask("Actually, how many people are coming?")
        with self.assertRaisesRegex(ValueError, "my question"):
            self.board.finish_speech("No, I meant yesterday.")
        await self.ask("My question.")
        self.assertEqual(self.payload()["question"], "I meant yesterday")
        self.assertEqual(a.revision, 0)
        self.planner.assert_awaited_once()

    async def test_fragment_after_completed_reply_stays_read_only(self):
        self.runner.context = False
        await self.ask("How long is the workshop?")
        result = await self.ask("Sorry, I meant the class after that.")
        self.assertTrue(result.conversational)
        self.assertEqual(self.payload()["history"][0]["question"], "How long is the workshop?")
        self.planner.assert_not_called()

    async def test_old_paused_read_does_not_interrupt_a_later_conversation(self):
        self.runner.context = False
        self.planner.return_value = {"ask": "Which folder?"}
        old = await self.ask("Find an invoice")
        await self.ask("How can I introduce myself?")
        await self.ask("Could you put that into two short sentences?")
        reply = await self.ask("Actually, make that more formal.")
        self.assertTrue(reply.conversational)
        self.assertEqual((old.state, old.revision), ("paused", 0))
        self.planner.assert_awaited_once()

    async def test_an_approval_still_competes_with_recent_answers(self):
        self.runner.context = False
        self.screen.call.return_value = 'b2 button "Monday"'
        self.planner.return_value = {"app": "Diary", "step": "click b2"}
        task = await self.ask("Open Monday.")
        self.assertEqual(task.state, "review")
        await self.ask("What is due?")
        await self.ask("And who owns it?")
        with self.assertRaisesRegex(ValueError, "my question"):
            self.board.finish_speech("I meant Wednesday.")
        self.assertEqual(task.state, "review")
        self.assertFalse(task.approved)

    async def test_explicit_topic_change_excludes_older_questions(self):
        self.runner.context = False
        await self.ask("Who's on call?")
        await self.ask("New topic. How do I explain an eclipse?")
        self.assertEqual(self.payload()["history"], [])
        await self.ask("Could you put this in a short paragraph?")
        self.assertEqual([t["question"] for t in self.payload()["history"]],
                         ["New topic. How do I explain an eclipse?"])
        self.assertFalse(question("Put this in a file named summary"))
        self.planner.assert_not_called()
