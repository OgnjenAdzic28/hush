import asyncio
import re
import unittest
import tempfile
from pathlib import Path

from hush_voice.board import Board, Job
from hush_voice.driver import Runner, plan_prompt
from hush_voice.liveplan import Draft
from hush_voice.plans import VIEW, evidence, proposal, view_step, views


class CheckedPlans(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.title = "Studio"
        self.view, self.capacity, self.room = "List", "20", "Atrium"
        self.calls, self.reads, self.proposals = [], 0, 0
        self.hold, self.released = asyncio.Event(), asyncio.Event()
        self.released.set()
        self.reset = self.ignore = self.legacy = self.form = False
        self.runner = Runner(["Atlas"], automatic=True, factory=lambda i: self)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.runner.workflows.root = Path(directory.name)
        self.board = Board(self.runner, lambda _: None)
        self.addAsyncCleanup(self.board.close)

    def screen(self):
        lines = [f'# Atlas · window "{self.title}" 800x640',
                 f't1 field "Capacity" = "{self.capacity}"',
                 f't2 field "Room" = "{self.room}"',
                 'b1 button "Post"']
        if not self.form:
            lines.append('e1 toolbar')
        for i, name in enumerate(("List", "Map"), 1):
            state = "on" if self.view == name else "off"
            lines.append(f'  c{i} radio "{name}" = {state}')
        return "\n".join(lines) + "\n"

    async def call(self, method, **args):
        self.assertEqual(args["app"], "Atlas")
        if method == "observe":
            self.reads += 1
            return self.screen()
        self.assertEqual(method, "plan")
        self.assertEqual(args["window"], self.title)
        step, = args["steps"]
        self.calls.append(step)
        self.hold.set()
        await self.released.wait()
        if self.legacy:
            raise ValueError("unknown tool plan")
        if not self.ignore:
            if step.startswith(("select radio", "select row")):
                self.view = step.split('"')[1]
            elif step.startswith("set field"):
                m = re.fullmatch(r'set field "(\w+)" "([^"]*)" from "([^"]*)"', step)
                self.assertEqual(getattr(self, m[1].lower()), m[3])
                setattr(self, m[1].lower(), m[2])
                if self.reset and len(self.calls) == 2:
                    self.capacity = "10"
            else:
                self.fail(step)
        return "# 1/1 steps verified · 0 already satisfied\n" + self.screen()

    async def close(self):
        pass

    async def say(self, goal):
        self.board.finish_speech(goal)
        job = self.board.jobs[self.board.serial]
        await job.task
        return job

    async def planner(self, job, apps):
        self.proposals += 1
        if self.proposals == 1:
            return {"app": "Atlas", "window": self.title, "plan": [
                'select radio "Map"', 'select radio "List"']}
        return {"app": "Atlas", "done": "Back on List.", "evidence": 'radio "List" = on'}

    async def test_withdrawn_sequences_never_reach_an_available_planner(self):
        self.runner.planner, self.runner.context = self.planner, True
        for phrase in ("Show Map then show List. Actually stop.",
                       "Select Map and then select List, no, wait, cancel that.",
                       "In Atlas, show Map then show List, stop."):
            job = await self.say(phrase)
            self.assertEqual(job.state, "stopped", job.note)
            self.assertIsNone(job.proof)
        self.assertEqual((self.proposals, self.reads, self.calls), (0, 0, []))

    async def test_explicit_single_view_uses_the_same_local_verification(self):
        self.runner.planner, self.runner.context = self.planner, True
        job = await self.say("In Atlas, select the Map view")
        self.assertEqual(job.state, "done", job.note)
        self.assertEqual(self.calls, ['select radio "Map"'])
        self.assertEqual((self.proposals, self.reads), (0, 1))
        self.assertEqual(job.proof["evidence"], 'radio "Map" = on')

    async def test_shortened_window_titles_never_reach_an_exact_call(self):
        self.title = "a" * 60 + "…"
        job = await self.say("Show Map then select List")
        self.assertEqual(self.calls, [])
        job.seen = {"app": "Atlas"}, self.screen()
        with self.assertRaises(ValueError):
            proposal(job, ["Atlas"], {"app": "Atlas", "window": self.title,
                                      "plan": ['select radio "Map"']})

    async def test_two_literal_views_without_planner_or_extra_reads(self):
        self.runner.planner = self.planner
        job = await self.say("In Atlas, show Map and then switch to the List view.")
        self.assertEqual(job.state, "done", job.note)
        self.assertEqual(self.calls, ['select radio "Map"', 'select radio "List"'])
        self.assertEqual((self.reads, self.proposals), (1, 0))
        self.assertEqual(job.proof["evidence"], 'radio "List" = on')
        with self.assertRaisesRegex(ValueError, "checked plan"):
            self.runner.workflows.save(job, "trip")

    async def test_punctuation_at_the_boundary_and_compound_view_names(self):
        job = await self.say("Show Map. Then select List.")
        self.assertEqual(job.state, "done", job.note)
        screen = 'p1 tab "TimeLine" = "0"\np2 tab "Stop" = "0"\n'
        phrase = VIEW.fullmatch("Show time line")
        self.assertEqual(view_step(phrase, screen), 'select tab "TimeLine"')
        self.assertIsNone(view_step(phrase, screen + 'p3 tab "Time Line" = "0"\n'))
        self.assertIsNone(view_step(VIEW.fullmatch("Show Stop"), screen))

    async def test_edit_binds_old_values_and_rechecks_earlier_effects(self):
        text = "Set capacity to 30 then change room to Hall A"
        job = await self.say(text)
        self.assertEqual(job.state, "done", job.note)
        self.assertEqual(self.calls, ['set field "Capacity" "30" from "20"',
                                      'set field "Room" "Hall A" from "Atrium"'])
        self.calls.clear()
        self.capacity, self.room, self.reset = "20", "Atrium", True
        job = await self.say(text)
        self.assertEqual(job.state, "failed")
        self.assertIn("earlier setting", job.note)
        self.assertIsNone(job.proof)

    async def test_no_automatic_action_on_ambiguous_or_incomplete_clauses(self):
        for text in ("Set capacity to 30 then change password to Test",
                     "Set capacity to 30 then change capacity to 40",
                     "Set room to Here then change missing to 10",
                     "Show Map then select List unless it is empty",
                     "Switch to Map then show List, actually stop"):
            await self.say(text)
        self.form = True
        await self.say("Show Map then select List")
        self.assertFalse(self.calls)

    async def test_stop_during_dispatch_discards_the_rest(self):
        self.released.clear()
        self.board.finish_speech("Show Map then select List")
        job = self.board.jobs[1]
        try:
            await asyncio.wait_for(self.hold.wait(), 2)
            self.board.submit("stop task 1")
        finally:
            self.released.set()
        await job.task
        self.assertEqual(self.calls, ['select radio "Map"'])
        self.assertIsNone(job.checked)
        self.assertIsNone(job.proof)
        self.assertTrue(job.acted)

    async def test_correction_during_dispatch_discards_the_remaining_actions(self):
        self.released.clear()
        self.board.finish_speech("Show Map then select List")
        job = self.board.jobs[1]
        try:
            await asyncio.wait_for(self.hold.wait(), 2)
            self.board.submit("change task 1, stay in Map")
        finally:
            self.released.set()
        await job.task
        if job.task:
            await job.task
        self.assertEqual(self.calls, ['select radio "Map"'])
        self.assertEqual(job.revision, 1)
        self.assertIsNone(job.checked)
        self.assertIsNone(job.proof)
        self.assertTrue(job.acted)

    async def test_scope_requires_the_speaker_to_name_one_allowed_app(self):
        self.runner.apps = ["Atlas", "Compass"]
        await self.say("Show Map then select List")
        self.assertFalse(self.calls)
        job = await self.say("In Atlas, show Map then select List")
        self.assertEqual(job.state, "done", job.note)
        self.assertEqual(self.calls, ['select radio "Map"', 'select radio "List"'])

    async def test_failed_effect_or_old_hush_cannot_retry(self):
        self.ignore = True
        job = await self.say("Show Map then select List")
        self.assertEqual(job.state, "failed")
        self.assertIsNone(job.proof)
        self.legacy = True
        job = await self.say("Show Map then select List")
        self.assertEqual(job.state, "failed")
        self.assertEqual(self.calls, ['select radio "Map"'] * 2)

    async def test_planner_needs_review_for_each_step_and_a_new_result_decision(self):
        self.runner.planner, self.runner.context = self.planner, True
        job = await self.say("Briefly show where things are, and then return.")
        self.assertEqual(job.state, "review", job.note)
        self.assertFalse(self.calls)
        self.assertEqual(job.describe()["step"], 'select radio "Map"')
        self.capacity = "99"
        self.board.submit("approve task 1")
        await job.task
        self.assertEqual(job.state, "review")
        self.assertFalse(self.calls)
        self.board.submit("approve task 1")
        await job.task
        self.assertEqual(job.describe()["step"], 'select radio "List"')
        self.assertEqual((self.proposals, len(self.calls)), (1, 1))
        self.board.submit("approve task 1")
        await job.task
        self.assertEqual((job.state, self.proposals, len(self.calls)), ("done", 2, 2))

    async def test_rows_require_review_even_with_automatic_actions(self):
        def sidebar():
            lines = ['# Atlas · window "Studio" 800x640', 'e1 tree "Categories"']
            for i, name in enumerate(("List", "Map"), 1):
                state = " [selected, expanded]" if self.view == name else ""
                lines.append(f'  i{i} row "{name}"{state}')
            return "\n".join(lines) + "\n"

        async def rows(job, apps):
            if self.calls:
                return {"app": "Atlas", "done": "On Map.", "evidence": 'row "Map" [selected, expanded]'}
            return {"app": "Atlas", "window": self.title, "plan": ['select row "Map"']}

        self.screen = sidebar
        self.assertFalse(list(views(sidebar())))
        self.runner.planner, self.runner.context = rows, True
        job = await self.say("In Atlas, show Map view")
        self.assertEqual(job.state, "review", job.note)
        self.assertEqual(job.describe()["step"], 'select row "Map"')
        self.assertEqual(self.calls, [])
        self.board.submit("approve task 1")
        await job.task
        self.assertEqual((job.state, self.calls), ("done", ['select row "Map"']), job.note)

    def test_row_evidence_requires_one_exact_selected_label(self):
        step = 'select row "North"'
        for other in ('i1 row "North" [expanded]', 'i1 row "North" = on',
                      'i1 row "North" [disabled, selected]', 'i1 row "North West" [selected]',
                      'i1 row "North" [selected]\ni2 row "North" [selected]'):
            self.assertIsNone(evidence(step, other))

    def test_partial_speech_and_untrusted_plans_cannot_approve_or_mix_verbs(self):
        draft = Draft("Show Map", [{"app": "Atlas", "outline": self.screen()}])
        self.assertNotIn('"plan":', plan_prompt(draft, ["Atlas"]))
        job = Job(1, "Check map")
        job.seen = {"app": "Atlas"}, self.screen()
        valid = {"app": "Atlas", "window": self.title, "plan": ['select radio "Map"']}
        for override in ({"app": "Elsewhere"}, {"window": "Wrong"}, {"spoken": True},
                         {"plan": [*valid["plan"], "key enter"]}, {"plan": ["click b1"]},
                         {"plan": valid["plan"] * 9}, {"step": "click b1"}):
            with self.assertRaises(ValueError):
                proposal(job, ["Atlas"], {**valid, **override})
        job.previous_question = "Where?"
        with self.assertRaises(ValueError):
            proposal(job, ["Atlas"], valid)
