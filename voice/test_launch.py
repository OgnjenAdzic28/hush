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
        self.day = 4
        self.advance = True

    async def call(self, tool, app, **options):
        self.calls.append((tool, app, options))
        if tool == "act":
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
        self.assertEqual([args["steps"] for tool, _, args in self.device.calls if tool == "act"],
                         [["focus t2"]])
        self.board.finish_speech("Go to Studio and look up Leah.")
        job = self.board.jobs[1]
        await job.task
        self.assertEqual((self.device.query, job.state), ("Leah", "done"))

    async def test_navigation_checks_every_day(self):
        from hush_voice.dayview import navigate
        from hush_voice.board import Job
        job = Job(1, "Show Thursday")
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
