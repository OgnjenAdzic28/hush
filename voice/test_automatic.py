import asyncio
import unittest

from hush_voice.board import Board
from hush_voice.driver import Runner
from hush_voice.permissions import authorized_click, explicit, routine
from test_edits import Desktop


class DuringSpeech(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.desktop = Desktop()
        self.board = Board(Runner(["LibreOffice", "TextEdit"], automatic=True,
                                  factory=lambda _: self.desktop), lambda _: None)
        self.addAsyncCleanup(self.board.close)

    async def start(self):
        self.board.partial("Change capacity to 30.")
        self.assertFalse(self.board.jobs)
        self.board.partial("Change capacity to 30 and also...")
        async with asyncio.timeout(1):
            while self.desktop.capacity != "30":
                await asyncio.sleep(0)
        self.assertFalse(self.board.jobs[1].task.done())

    async def test_real_step_before_final_and_no_duplicate(self):
        await self.start()
        self.board.partial("Change capacity to 30 and also change room")
        self.board.finish_speech("Change capacity to 30 and also change room to Hall A.")
        await asyncio.gather(*(j.task for j in self.board.jobs.values()))
        self.assertEqual((self.desktop.capacity, self.desktop.room), ("30", "Hall A"))
        self.assertEqual(len(self.desktop.acts), 2)
        self.assertTrue(all(j.proof for j in self.board.jobs.values()))

    async def test_withdrawal_and_changed_final(self):
        await self.start()
        self.board.partial("Change capacity to 13 and also...")
        self.board.finish_speech("Change capacity to 13.")
        await asyncio.gather(*(j.task for j in self.board.jobs.values()))
        self.assertEqual(self.desktop.capacity, "13")
        self.assertEqual(self.board.jobs[1].state, "stopped")

    async def test_never_restore_over_another_edit(self):
        await self.start()
        self.desktop.capacity = "50"
        self.board.withdraw()
        await self.board.jobs[1].task
        self.assertEqual(self.desktop.capacity, "50")
        self.assertEqual(self.board.jobs[1].state, "failed")

    async def test_muting_restores_value(self):
        await self.start()
        self.board.withdraw()
        await self.board.jobs[1].task
        self.assertEqual(self.desktop.capacity, "18")

    async def test_no_writes_from_uncertain_partial_or_sensitive_request(self):
        for words in ("Change capacity to 30", "Change capacity to 31 and also...",
                      "Set the password to 42 and also", "Post this draft and also",
                      "Delete the selected file", "Set room to Blue and also"):
            self.board.partial(words)
        self.assertFalse(self.board.jobs)


DRAFT = '# Mail · window "New Message" 600x400\n  t1 textarea = "Hello"\n  b1 button "Send"'


class Review(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.outline = DRAFT
        self.calls = []
        self.step = 'click b1'
        self.receipt = "# 1/1 steps"
        self.board = Board(Runner(["Mail"], self.plan, automatic=True, factory=lambda _: self),
                           lambda _: None)
        self.addAsyncCleanup(self.board.close)

    async def plan(self, job, apps):
        return {"app": "Mail", "step": self.step}

    async def call(self, verb, **args):
        if verb == "observe":
            return self.outline
        self.calls.append(args["steps"])
        return self.receipt

    async def close(self):
        pass

    async def say(self, text):
        self.board.finish_speech(text)
        job = self.board.jobs[self.board.serial]
        await job.task
        return job.state

    async def test_only_explicit_final_can_send(self):
        self.board.partial("Send this draft")
        for goal in ("Write a draft", "Don't send this draft", "Send this draft if ready",
                     "Send this draft?", "In Notes, send this draft", "Delete this draft"):
            self.assertIn(await self.say(goal), ("review", "paused"))
        self.assertFalse(self.calls)
        self.assertEqual(await self.say("Send this draft."), "done")
        self.assertEqual(self.calls, [['click button "Send"']])

    async def test_user_protections_still_require_click(self):
        self.receipt = "# stopped at step 1: the user wants to be asked before sending"
        self.assertEqual(await self.say("Send this draft."), "review")
        self.assertEqual(self.calls, [['click button "Send"']])

    def test_selected_item_must_match(self):
        request = explicit("In Files, delete the selected file named Notes", ["Files", "Mail"])
        files = '# Files · window "Documents" 400x300\nr1 row "Notes" [selected]\nb2 button "Delete"'
        self.assertEqual(authorized_click(request, files), 'click button "Delete"')
        self.assertIsNone(authorized_click(request, files.replace("Notes", "Other")))
        self.assertIsNone(authorized_click(request, files + '\nr2 row "Other" [selected]'))

    def test_no_remote_submit_or_overwrite_by_typing(self):
        blank = DRAFT.replace("Hello", "")
        def allowed(step, screen=blank):
            return routine("Write an invitation", ["Mail"], "Mail", step, screen)
        self.assertTrue(allowed('paste t1 "Invitation"'))
        self.assertFalse(allowed('paste t1 "Invitation"', DRAFT))
        for step in ('type "Yes\\n"', 'click button "Send"', 'click b1', 'menu Message > Send'):
            self.assertFalse(allowed(step))

    async def test_selection_changed_before_click(self):
        before = self.outline
        async def change(verb, **args):
            answer = await self.call(verb, **args)
            self.outline = before.replace("Hello", "Another draft")
            return answer
        device = Desktop()
        device.call = change
        self.board.runner.factory = lambda _: device
        self.assertEqual(await self.say("Send this draft"), "paused")
        self.assertFalse(self.calls)

    async def test_only_explicit_post_and_only_once(self):
        self.outline = DRAFT.replace("New Message", "Draft").replace("Send", "Post")
        self.assertEqual(await self.say("Prepare this draft"), "review")
        self.assertEqual(await self.say("Post this draft"), "done")
        self.assertEqual(self.calls, [['click button "Post"']])

    async def test_keypad_uses_exact_native_steps_and_reads_the_result(self):
        self.board.runner.apps = ["Calculator"]
        keys = ["All Clear", "8", "4", "Divide", "7", "Equals"]
        self.outline = '# Calculator · window "Calculator" 230x408\n' + "\n".join(
            f'b{i} button "{key}"' for i, key in enumerate(keys))
        async def keypad(verb, **args):
            if verb == "act":
                self.assertTrue(args["native"])
                self.assertEqual(len(args["steps"]), 1)
                if args["steps"] == ['click button "Equals"']:
                    self.outline += '\ne4 text "84 ÷ 7 12"'
            return await self.call(verb, **args)
        device = Desktop()
        device.call = keypad
        self.board.runner.factory = lambda _: device
        self.assertEqual(await self.say("In Calculator, type 84 divided by 7 and press equals."), "done")
        self.assertEqual(self.calls, [[f'click button "{key}"'] for key in keys])
        self.assertEqual(self.board.jobs[1].note, "84 ÷ 7 = 12")

    async def test_long_draft_rechecks_the_hidden_suffix_before_sending(self):
        prefix = "A" * 79
        self.outline = DRAFT.replace('"Hello"', f'"{prefix}…" (100 chars)')
        suffixes = iter(["a", "a", "b", "c"])

        async def read(verb, **args):
            if args.get("focus") == "t1":
                return f't1 textarea = "{prefix}{next(suffixes) * 21}"'
            return await self.call(verb, **args)

        device = Desktop()
        device.call = read
        self.board.runner.factory = lambda _: device
        self.assertEqual(await self.say("Send this draft."), "done")
        self.assertEqual(await self.say("Send this draft."), "paused")
        self.assertEqual(self.calls, [['click button "Send"']])
