import asyncio
import unittest
from datetime import date

from hush_voice.board import Board
from hush_voice.calculator import calculation
from hush_voice.dayview import requested_day
from hush_voice.driver import Runner
from hush_voice.launch import launch


class Native:
    def __init__(self):
        self.calls = []
        self.closed = False
        self.opened = asyncio.Event()
        self.query = ""
        self.busy = False
        self.day = 4
        self.advance = True

    async def call(self, tool, app, **options):
        self.calls.append((tool, app, options))
        if tool == "act":
            if self.busy:
                self.busy = False
                raise ValueError("another agent is acting on this window")
            step, = options["steps"]
            if step == 'click button "next day"' and self.advance:
                self.day += 1
            if step.startswith("set t2 "):
                self.query = step.split('"')[1]
            return "# 1/1 steps · ok"
        if not options.get("native"):
            self.opened.set()
        return (f'# {app} · window "Projects" 720x480\nt2 search "Search" = "{self.query}"\n'
                f'e2 group "Day Calendar Area" = "January {self.day}, 2027"\n'
                'b3 button "next day"\nb5 button "Delete"')

    async def close(self):
        self.closed = True


class OpenWhileSpeaking(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.device = Native()
        self.plans = []
        async def planner(job, apps):
            self.plans.append(job.history.copy())
            return {"app": "Studio", "step": "click b5"}
        self.runner = Runner(["Studio", "TextEdit", "Calculator"], planner,
                             automatic=True, factory=lambda _: self.device)
        self.board = Board(self.runner, lambda _: None)
        self.addAsyncCleanup(self.board.close)

    async def test_any_app_starts_before_final_and_sensitive_steps_still_wait(self):
        self.board.partial("Could you open Studio and organize")
        await asyncio.wait_for(self.device.opened.wait(), 1)
        self.board.partial("Could you open Studio and organize the oldest plan?")
        self.assertEqual([c[:2] for c in self.device.calls], [("observe", "Studio")])
        self.assertFalse(self.plans)
        self.board.finish_speech("Could you open Studio and organize the old plans?")
        job = self.board.jobs[1]
        await job.task
        self.assertEqual(job.state, "review")
        self.assertIn("Projects", self.plans[0][0]["outline"])
        self.assertFalse(any(c[0] == "act" for c in self.device.calls))

    async def test_correction_cancels_queued_launch_without_sending_input(self):
        async with self.runner.lock("Studio"):
            self.board.partial("Go to Studio and send")
            await asyncio.sleep(0)
            self.board.partial("Go to Text Edit and read")
            self.board.finish_speech("Open Text Edit.")
        await self.board.jobs[1].task
        self.assertEqual([c[:2] for c in self.device.calls], [("observe", "TextEdit")])
        self.assertFalse(self.plans)

    async def test_two_matching_partials_start_a_new_app_without_a_planner(self):
        self.runner.apps = ["PaperAirplane"]
        self.board.partial("Let me see Paper Airplane.")
        self.board.partial("Let me see Paper Airplane and…")
        await asyncio.wait_for(self.device.opened.wait(), 1)
        self.assertEqual(self.device.calls[0][:2], ("observe", "PaperAirplane"))
        self.assertFalse(self.plans)

    async def test_question_releases_the_connection_used_to_open_the_app(self):
        sessions = []
        def connect(_):
            device = Native()
            sessions.append(device)
            return device

        async def answer(data):
            self.assertEqual(data["source_app"], "Studio")
            return {"reply": "January 4.", "evidence": "January 4"}

        self.runner.factory, self.runner.conversation = connect, answer
        self.board.finish_speech("Open Studio and tell me which date is selected.")
        job = self.board.jobs[1]
        await job.task
        await self.runner.close()
        self.assertEqual(job.state, "done")
        self.assertTrue(sessions and all(s.closed for s in sessions))

    async def test_follow_up_uses_the_new_day_with_window_context_enabled(self):
        prompts = []

        async def answer(data):
            prompts.append(data)
            if "source_app" in data:
                return {"reply": "January 4.", "evidence": "January 4"}
            return {"reply": "January 5."}

        self.runner.apps = ["Studio"]
        self.runner.context = True
        self.runner.conversation = answer
        first = "Open Studio and summarize the current day."
        self.board.finish_speech(first)
        await self.board.jobs[1].task
        self.assertEqual(self.board.jobs[1].note, "January 4.")
        self.device.day = 5
        self.board.finish_speech("What about now?")
        await self.board.jobs[2].task
        self.assertEqual(prompts[-1]["history"][0]["question"], first)
        self.assertNotIn("January 4", str(prompts[-1]))
        self.assertIn("January 5", prompts[-1]["window"])

    async def test_follow_up_after_a_named_app_question(self):
        requests = []
        async def answer(data):
            requests.append(data)
            if "source_app" in data:
                return {"reply": "January 4.", "evidence": "January 4"}
            return {"reply": "Which review?"}

        self.runner.conversation = answer
        first = "Go to Studio and tell me what date is selected."
        for index, text in enumerate([first, "Actually, I meant the other review."], 1):
            self.board.finish_speech(text)
            job = self.board.jobs[index]
            await job.task
            self.assertEqual(job.state, "done")
            self.assertTrue(job.conversational)
        self.assertEqual(requests[1]["history"][0]["question"], first)
        self.assertNotIn("January 4", str(requests[1]))

    async def test_move_verifies_the_original_and_new_value_in_only_the_named_app(self):
        day = "Tuesday"

        async def note(tool, app, **options):
            nonlocal day
            self.assertEqual(app, "TextEdit")
            if tool == "act":
                self.assertEqual(options["steps"], ['select-text t1 "Tuesday"', 'paste t1 "Thursday"'])
                day = "Thursday"
                return "# 2/2 steps"
            return f'# TextEdit · window "Plan" 640x480\nt1 textarea = "Design review: {day}"'

        self.device.call = note
        self.runner.planner = None
        for index, original in enumerate(("Monday", "Tuesday"), 1):
            self.board.finish_speech(f"Go to TextEdit and move the design review from {original} to Thursday.")
            job = self.board.jobs[index]
            await job.task
            self.assertEqual(job.state, "paused" if index == 1 else "done")
            self.assertEqual(day, "Tuesday" if index == 1 else "Thursday")
        self.assertIn("Thursday", job.proof["evidence"])

    async def test_moving_an_entry_needs_one_destination(self):
        async def observe(tool, app, **options):
            self.assertEqual(tool, "observe")
            return f'# {app} · window "Plan" 640x480\nt1 textarea = "Design review: Tuesday"'

        self.device.call = observe
        self.runner.planner = None
        for index, text in enumerate([
            "Move the design review from Tuesday to Thursday in Calendar",
            "Go to TextEdit and move the design review from Tuesday to Thursday in Calendar",
        ], 1):
            self.board.finish_speech(text)
            job = self.board.jobs[index]
            await job.task
            self.assertEqual(job.state, "paused")
            self.assertFalse(job.acted)

    async def test_no_unrequested_launch(self):
        for text in ("Open Stud", "Don't open Studio", "Open Studio Pro", "Open Mail",
                     "Say open Studio and delete", "Can you open Studios and go"):
            self.board.partial(text)
            self.board.partial(text)
        self.runner.automatic = False
        self.board.partial("Open Studio and find the budget")
        await asyncio.sleep(0)
        self.assertFalse(self.device.calls)

    async def test_search_is_bound_to_the_final_query(self):
        self.board.partial("Go to Studio and look up Maya")
        await asyncio.wait_for(self.device.opened.wait(), 1)
        self.assertEqual(self.device.query, "")
        self.assertFalse(any(tool == "act" for tool, _, _ in self.device.calls))
        self.device.busy = True
        self.board.finish_speech("Go to Studio and look up Leah.")
        job = self.board.jobs[1]
        await job.task
        self.assertEqual((self.device.query, job.state), ("Leah", "done"))

    async def test_navigation_checks_every_day(self):
        from hush_voice.dayview import navigate
        from hush_voice.board import Job
        job = Job(1, "Show Thursday")
        self.device.busy = True
        try:
            state, _ = await navigate(self.runner, job, "Studio", date(2027, 1, 7))
            self.assertEqual((state, self.device.day), ("done", 7))
            self.device.advance = False
            state, _ = await navigate(self.runner, job, "Studio", date(2027, 1, 9))
            self.assertEqual((state, self.device.day), ("paused", 7))
        finally:
            self.runner.release(job)

    def test_natural_requests(self):
        apps = self.runner.apps
        for goal in ("Open Calculator and type in 84 and then divide that by 7.",
                     "Open calculator and split $84 seven ways for me."):
            _, expression = calculation(goal, apps, launch(goal, apps))
            self.assertEqual(expression, "84 ÷ 7")
        self.assertEqual(requested_day("show me my meetings on Friday", date(2026, 12, 30)),
                         date(2027, 1, 1))
        self.assertIsNone(launch("Open Music and play", ["Music", "Music and Play"]))
