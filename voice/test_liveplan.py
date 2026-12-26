import asyncio
import unittest
from unittest.mock import patch
from hush_voice.board import Board, Job
from hush_voice.driver import Runner, plan_prompt
from hush_voice.liveplan import Draft, navigation


class Speaking(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.screen = ('# Atlas · window "Studio" 800x640\n'
                       'p1 tab "List" = "1" [selected]\np2 tab "Map" = "0"\nb1 button "Post"')
        self.apps = 'Atlas · running'
        self.acts = []
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.prompts = []
        self.plan = {"app": "Atlas", "step": "click p2"}
        self.runner = Runner(["Atlas", "Other"], self.planner, automatic=True, factory=lambda i:self)
        self.board = Board(self.runner, lambda _: None)
        self.addAsyncCleanup(self.board.close)

    async def planner(self, job, apps):
        self.prompts.append(plan_prompt(job, apps))
        if getattr(job, "listening", False):
            self.started.set()
            await self.release.wait()
            return self.plan
        if "Zoom In" in job.goal:
            return {"app": "Atlas", "done": "Zoomed in", "evidence": 'field "Zoom" = "110%"'}
        return {"app": "Atlas", "done": "Map shown", "evidence": 'tab "Map" = "1"'}

    async def call(self, tool, **kw):
        if tool == "apps":
            return self.apps
        if tool == "act":
            self.acts.append(kw)
            if kw["steps"] == ["click b2"]:
                self.screen = self.screen.replace('"100%"', '"110%"')
            self.screen = self.screen.replace('Map" = "0"', 'Map" = "1" [selected]')
            return "# 1/1 steps"
        return self.screen

    async def close(self):
        pass

    async def begin(self):
        self.board.partial("In Atlas switch to the map")
        self.board.partial("In Atlas switch to the map and")
        await asyncio.wait_for(self.started.wait(), 1)

    async def test_plans_and_navigates_during_speech_then_verifies_without_repeating(self):
        await self.begin()
        self.release.set()
        await self.board.live_plan.task
        self.assertEqual(self.acts, [{"app": "Atlas", "steps": ["click p2"], "window": "Studio"}])
        self.assertFalse(self.board.jobs)
        self.board.finish_speech("In Atlas switch to the map and check which view is selected.")
        job = self.board.jobs[1]
        await job.task
        self.assertEqual(job.state, "done")
        self.assertIn("already_performed_while_speaking", self.prompts[-1])
        self.assertIn("check which view", self.prompts[-1])
        self.assertEqual(len(self.acts), 1)

    async def test_sensitive_planner_input_never_runs(self):
        await self.begin()
        self.plan = {"app": "Atlas", "step": "click b1"}
        self.release.set()
        await self.board.live_plan.task
        self.assertFalse(self.acts)

    async def test_final_button_request_verifies_the_early_click_once(self):
        self.runner.apps = ["Atlas"]
        self.runner.buttons = self.runner.context = True
        self.screen += '\nb2 button "Zoom In"\nt1 field "Zoom" = "100%"'
        self.plan = {"app": "Atlas", "step": "click b2"}
        self.release.set()
        self.board.partial("Please click Zoom In and also")
        self.board.partial("Please click Zoom In and also set")
        await self.board.live_plan.task
        self.assertEqual(len(self.acts), 1)
        # Recognition can remove a trailing fragment from the final text.
        self.board.finish_speech("Please click Zoom In.")
        job = self.board.jobs[1]
        await job.task
        self.assertEqual(len(self.acts), 1)
        self.assertEqual(job.state, "done")
        self.assertTrue(job.proof)
        self.assertIn("already_performed_while_speaking", self.prompts[-1])
        self.assertEqual(len(job.history), 2)  # One fresh view, then proof.

    async def test_no_new_attempt_when_the_early_receipt_is_missing(self):
        await self.begin()
        self.release.set()
        await self.board.live_plan.task
        self.board.live_plan.draft.performed.clear()
        self.board.finish_speech("In Atlas switch to the map")
        job = self.board.jobs[1]
        await job.task
        self.assertEqual(job.state, "paused")
        self.assertEqual(len(self.acts), 1)
        self.assertEqual(len(self.prompts), 1)

    async def test_missing_wake_word_does_not_repeat_a_dispatched_scroll(self):
        self.screen += '\ne3 web "Guide"'
        words = "In Atlas scroll down"
        self.board.partial(words)
        self.board.partial(words + " and")
        await self.board.live_plan.task
        self.assertEqual(len(self.acts), 1)
        self.board.withdraw()
        self.board.partial(words)
        self.board.partial(words + " and")
        if task := self.board.live_plan.task:
            await task
        self.assertEqual(len(self.acts), 1)
        with patch.object(self.board, "schedule"):
            self.board.finish_speech(words)
        self.assertTrue(self.board.jobs[1].draft.performed)

    async def test_abandoned_utterance_does_not_swallow_the_next_request(self):
        self.screen += '\ne3 web "Guide"'
        for count in (1, 2):
            self.board.partial("In Atlas scroll down")
            self.board.partial("In Atlas scroll down and")
            await self.board.live_plan.task
            self.assertEqual(len(self.acts), count)
            self.board.withdraw(final=True)

    async def test_planner_cannot_automatically_repeat_a_scroll(self):
        self.screen += '\ne3 web "Guide"'
        self.board.partial("In Atlas scroll down")
        self.board.partial("In Atlas scroll down and")
        await self.board.live_plan.task

        async def repeat(job, apps):
            return {"app": "Atlas", "step": "scroll e3 down 16"}

        self.runner.planner = repeat
        self.board.finish_speech("In Atlas scroll down")
        job = self.board.jobs[1]
        await job.task
        self.assertEqual(job.state, "review")
        self.assertEqual(len(self.acts), 1)

    async def test_a_revised_target_after_dispatch_stops_the_utterance(self):
        await self.begin()
        self.release.set()
        await self.board.live_plan.task
        with self.assertRaises(ValueError):
            self.board.finish_speech("In Atlas switch to the list instead.")
        self.assertFalse(self.board.jobs)
        self.assertEqual(len(self.acts), 1)

    async def test_switching_to_the_app_stops_input(self):
        await self.begin()
        self.apps += " · front (the user's app)"
        self.release.set()
        await self.board.live_plan.task
        self.assertFalse(self.acts)

    async def test_correction_during_planning(self):
        await self.begin()
        self.board.partial("In Atlas switch to the map actually no")
        self.release.set()
        await self.board.live_plan.close()
        self.assertFalse(self.acts)

    async def test_recheck_after_planning(self):
        await self.begin()
        self.screen = self.screen.replace("Studio", "Elsewhere")
        self.release.set()
        await self.board.live_plan.task
        self.assertFalse(self.acts)

    async def test_unaddressed_or_revised_fragments_cannot_plan(self):
        self.board.partial("In Atlas switch to the map")
        self.board.partial("Don't switch to the map")
        self.board.partial("Don't switch to the map please")
        self.board.withdraw()
        await self.board.live_plan.close()
        self.assertFalse(self.prompts)

    def test_no_unrequested_steps(self):
        for step in ("click b1", "click p1", "click p2", "click p2\nclick b1", "key enter",
                     "scroll down 3", 'type "Map"'):
            self.assertIsNone(navigation("In Atlas show the list", step, self.screen))

    def test_questions_do_not_authorize_navigation(self):
        with patch.object(self.board, "schedule"):
            self.runner.conversation = True
            for goal in ("How do I scroll down in Atlas?", "Should I switch to a different account?"):
                self.board.submit(goal, spoken=True)
                self.assertTrue(self.board.jobs[self.board.serial].conversational)
        screen = self.screen + '\nb3 button "Today"'
        self.assertIsNone(navigation("How many meetings today?", "click b3", screen))
        self.assertEqual(navigation("Go to today", "click b3", screen), "click b3")

    async def test_scroll_kept_on_first_of_two_goals(self):
        self.screen += '\ne3 web "Guide"'
        self.board.partial("In Atlas scroll down")
        self.board.partial("In Atlas scroll down and")
        await self.board.live_plan.task
        self.assertEqual(self.acts[0]["steps"], ["scroll e3 down 16"])
        with patch.object(self.board, "schedule"):
            self.board.finish_speech("In Atlas scroll down and also read Other")
        self.assertTrue(self.board.jobs[1].draft.performed)
        self.assertIsNone(self.board.jobs[2].draft)

    async def test_scroll_cannot_guess_an_app_or_region(self):
        self.runner.apps = ["Atlas"]
        self.release.set()
        self.plan = {"app": "Atlas", "step": "scroll e3 down 16"}
        self.screen += '\ne3 web "Guide"'
        for request in ("Scroll down in Safari", "In Atlas scroll down the sidebar"):
            with self.subTest(request=request):
                self.board.partial(request)
                self.board.partial(request + " and")
                if task := self.board.live_plan.task:
                    await task
                self.board.withdraw()
                self.assertFalse(self.acts)
        self.screen += '\ne4 list "Sidebar"'
        self.board.partial("In Atlas scroll down")
        self.board.partial("In Atlas scroll down and")
        await self.board.live_plan.task
        self.assertFalse(self.acts)

    async def test_new_target_during_the_final_check_stops_a_scroll(self):
        self.screen += '\ne3 web "Guide"'
        self.runner.apps = ["Atlas"]
        original = self.call

        async def updating(tool, **args):
            if tool == "apps":
                self.board.partial("In Atlas scroll down the sidebar")
            return await original(tool, **args)

        self.call = updating
        self.board.partial("In Atlas scroll down")
        self.board.partial("In Atlas scroll down")
        await self.board.live_plan.task
        self.assertFalse(self.acts)

    async def test_button_in_another_app_cannot_use_the_only_allowed_app(self):
        self.runner.apps = ["Atlas"]
        self.release.set()
        self.board.partial("Switch to the map")
        self.board.partial("Switch to the map in Safari")
        await self.board.live_plan.task
        self.assertFalse(self.acts)

    async def test_stop_during_refresh_prevents_editor_dispatch(self):
        app = "Visual Studio Code"
        self.runner.apps = [app]
        for error in (True, False):
            job = Job(1, "change retries from 3 to 5", draft=Draft("change retries", [{"app": app}]))

            async def stop(*args, **kwargs):
                job.revision += 1
                if error:
                    raise ValueError("gone")
                return self.screen

            with patch.object(self, "call", stop), patch("hush_voice.editor.replace") as replace:
                self.assertEqual(await self.runner.turn(job), ("stopped", ""))
                replace.assert_not_called()

    async def test_unfinished_edit_cannot_reach_editor(self):
        self.runner.apps = ["Visual Studio Code"]
        with patch("hush_voice.editor.replace") as replace:
            self.board.partial("change retries from 3 to 5")
            self.board.partial("change retries from 3 to 5 and also")
            job = self.board.early
            self.assertIsNotNone(job)
            self.board.withdraw()
            await job.task
            replace.assert_not_called()
