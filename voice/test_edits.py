import asyncio
import re
import unittest

from hush_voice.board import Board
from hush_voice.driver import Runner
from hush_voice.edits import Edit, edit_request, find, fits
from hush_voice.wording import explain, problem

SHEET = '''# LibreOffice · window "Workshop.xlsx" 910x692
    e4 table "Sheet Workshop"
      t8 field "A2" = "Registered"
      t9 field "B2" = "16"
      t15 field "A3" = "Capacity"
      t16 field "B3" = "{capacity}"
      t22 field "A4" = "Seats left"
      t23 field "B4" = "{left}"
      t85 combo "B3" = "B3"
        t86 textarea "B3" = "B3"
      t87 textarea = "{capacity}"'''
NOTICE = '''# TextEdit · window "Notice" 586x488
e1 dialog "Notice"
  t1 textarea = "Print workshop\\nRoom: {room}\\nBring a sketch."
    c1 checkbox "bold" = off'''


class Desktop:
    """A sheet with a formula and a text document, shared by every session."""

    def __init__(self):
        self.capacity, self.room = "18", "Studio A"
        self.running = {"LibreOffice", "TextEdit"}
        self.hidden = False
        self.busy = 0
        self.selected = None
        self.acts = []
        self.before_read = lambda: None

    async def call(self, name, app, steps=(), **_):
        await asyncio.sleep(0)
        if app not in self.running:
            raise ValueError(f"not found: {app} isn't running")
        if name == "observe":
            self.before_read()
            if app == "TextEdit":
                return NOTICE.replace("{room}", self.room)
            return SHEET.replace("{capacity}", self.capacity).replace(
                "{left}", str(int(self.capacity) - 16))
        self.acts.append((app, *steps))
        if self.busy:
            self.busy -= 1
            raise ValueError(f"unsupported: Hush Voice task 1 is acting on this {app} window (last step 1 s ago)")
        if "lane" in steps:
            self.hidden = False
        if self.hidden:
            return ("# 0/1 steps\n# stopped at step 1 (`x`): unsupported: "
                    f"{app} is hidden and takes no keys; run lane first")
        for step in steps:
            if value := re.fullmatch(r'set field "B3" "(.*)"', step):
                self.capacity = value[1]
            elif text := re.fullmatch(r'select-text t1 "(.*)"', step):
                self.selected = text[1]
            elif text := re.fullmatch(r'paste t1 "(.*)"', step):
                self.room = self.room.replace(self.selected, text[1])
        return f"# {len(steps)}/{len(steps)} steps · ok"

    async def close(self):
        pass


class Spoken(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.desktop = Desktop()
        self.asked = []
        self.start()

    def start(self, **options):
        async def plan(job, apps):
            self.asked.append(job.goal)
            return {"ask": "Which one?"}

        async def answer(data):
            if "source_app" not in data:
                return {"app": "LibreOffice", "read": True}
            left = re.search(r"B4: (\d+)", data["window"])
            return {"reply": f"{left[1]} seats are left.", "evidence": left[0]}

        self.runner = Runner(["LibreOffice", "TextEdit"], plan, conversation=answer,
                             factory=lambda _: self.desktop, **{"edits": True, **options})
        self.events = []
        self.board = Board(self.runner, self.events.append)
        self.addAsyncCleanup(self.board.close)

    async def say(self, text):
        self.board.finish_speech(text)
        while tasks := [j.task for j in self.board.jobs.values() if j.task]:
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 2)
            await asyncio.sleep(0)
        return self.board.jobs[self.board.serial]

    async def test_one_request_finishes_both_edits_and_a_question_sees_the_result(self):
        first = await self.say("How many seats are left?")
        self.assertEqual(first.note, "2 seats are left.")
        await self.say("Set the capacity to 30 and also set the room to Studio B.")
        self.assertEqual((self.desktop.capacity, self.desktop.room), ("30", "Studio B"))
        self.assertEqual([self.board.jobs[n].note for n in (2, 3)],
                         ["Capacity is now 30.\nSeats left: 14", "Room is now Studio B."])
        self.assertFalse(self.asked)
        again = await self.say("How many seats are left?")
        self.assertEqual(again.note, "14 seats are left.")

    async def test_an_old_reading_is_not_offered_as_an_answer(self):
        seen = []
        answer = self.runner.conversation

        async def watch(data):
            seen.append(data["history"])
            return await answer(data)

        self.runner.conversation = watch
        await self.say("How many seats are left?")
        await self.say("How many seats are left now?")
        self.assertNotIn("2 seats", str(seen[2]))
        self.assertIn("Read it again", str(seen[2]))
        self.assertIn("2 seats", str(seen[3]), "The full exchange goes with the fresh window")

    async def test_question_waits_for_the_edit_before_it(self):
        self.board.finish_speech("Set the capacity to 30")
        question = await self.say("How many seats are left?")
        self.assertEqual(question.note, "14 seats are left.")

    async def test_changed_window_is_never_written(self):
        reads = 0

        def move():
            nonlocal reads
            reads += 1
            if reads == 3:
                self.desktop.capacity = "20"

        self.desktop.before_read = move
        job = await self.say("Set the capacity to 30")
        self.assertFalse(self.desktop.acts)
        self.assertEqual((job.state, job.note), ("paused", "Which one?"))

    async def test_stop_before_the_write(self):
        self.desktop.before_read = lambda: self.board.submit("stop all")
        await self.say("Set the capacity to 30")
        self.assertFalse(self.desktop.acts)
        self.assertEqual(self.board.jobs[1].state, "stopped")

    async def test_ambiguous_missing_and_mismatched_requests_go_to_the_planner(self):
        for text in ("Set the budget to 30", "Set the capacity to large", "Set the room to 30",
                     "Set the capacity from 12 to 30", "Set the room to Studio B and email Ann"):
            await self.say(text)
        self.assertFalse(self.desktop.acts)
        self.assertEqual(len(self.asked), 5)

    async def test_without_a_planner_it_asks_what_to_change(self):
        self.runner.planner = None
        job = await self.say("Set the budget to 30")
        self.assertIn("I can’t find one “budget”", job.note)
        await self.say("capacity")
        self.assertEqual(self.board.serial, 1, "A short reply answers the open question")
        await self.say("Set the capacity to 30")
        self.assertEqual((self.board.serial, self.desktop.capacity), (2, "30"))

    async def test_correction_makes_the_new_edit(self):
        self.board.finish_speech("Set the capacity to 30")
        await self.say("Change task 1. Set the capacity to 24 instead.")
        self.assertEqual((self.board.serial, self.desktop.capacity), (1, "24"))

    async def test_closed_apps_stay_closed_and_hidden_ones_move_to_the_lane(self):
        self.desktop.running.remove("TextEdit")
        self.desktop.hidden = True
        self.board.prepare()
        await self.board.warming
        self.assertFalse(self.desktop.acts)
        self.assertEqual((await self.say("Set the capacity to 30")).state, "done")
        self.assertEqual(self.desktop.acts[-1], ("LibreOffice", "lane", 'set field "B3" "30"'))

    async def test_waits_for_another_task_to_free_the_window(self):
        self.desktop.busy = 1
        self.assertEqual((await self.say("Set the capacity to 30")).state, "done")
        self.assertEqual(self.desktop.capacity, "30")
        self.desktop.busy, self.runner.busy_seconds = 9, 0
        job = await self.say("Set the capacity to 24")
        self.assertEqual((job.state, job.note),
                         ("failed", "LibreOffice is busy with another task. Try again in a moment."))

    async def test_stop_while_waiting_prevents_the_change(self):
        self.desktop.busy = 1
        self.board.finish_speech("Set the capacity to 30")
        while not self.desktop.acts:
            await asyncio.sleep(0)
        self.board.submit("stop all")
        await asyncio.wait_for(asyncio.gather(self.board.jobs[1].task, return_exceptions=True), 2)
        self.assertEqual((len(self.desktop.acts), self.desktop.capacity), (1, "18"))

    async def test_off_by_default(self):
        self.start(edits=False)
        self.assertEqual((await self.say("Set the capacity to 30")).note, "Which one?")
        self.assertFalse(self.desktop.acts)

    async def test_planned_change_needs_a_click_and_shows_plain_words(self):
        async def plan(job, apps):
            if not job.history:
                return {"app": "TextEdit", "read": True}
            step = 'paste t1 "Studio C"' if job.steps else 'select-text t1 "Studio A"'
            return {"app": "TextEdit", "step": step}

        self.runner.planner = plan
        job = await self.say("Move the workshop somewhere bigger")
        self.assertEqual((job.state, job.note), ("review", "Replace “Studio A” with “Studio C”?"))
        row = self.events[-1]["jobs"][0]
        self.assertEqual((row["app"], row["step"]), ("TextEdit", 'paste t1 "Studio C"'))
        for yes in ("Yes", "Do it", "go ahead"):
            with self.assertRaisesRegex(ValueError, "Click Do it"):
                await self.say(yes)
        self.assertEqual(self.desktop.room, "Studio A")
        self.assertEqual((await self.say("No")).state, "stopped")
        self.assertEqual(self.desktop.room, "Studio A")


class Words(unittest.TestCase):
    def test_only_complete_requests(self):
        for text, edit in {
            "Set the capacity to 30.": Edit("capacity", "30"),
            "Could you change my room from Studio A to Studio B, please?": Edit("room", "Studio B", "Studio A"),
            "Set the capacity to 20\nCorrection: . Set the capacity to 24 instead": Edit("capacity", "24"),
            "update the Start time field to 10:30": Edit("Start time", "10:30"),
        }.items():
            self.assertEqual(edit_request(text), edit, text)
        for text in (
            "Set the capacity to 30, actually 24", "Set the capacity to 30 and save",
            "Set the capacity to the same as last week", "Set the capacity to it",
            "Set my password to hunter2", "Set the card number to 4242", "Set the recipient to Ann",
            "Set the total to =A1", 'Set the title to {secret}', "Don't set the capacity to 30",
            "Set the capacity to 30\nCorrection: use December", "Send the file to Ann",
        ):
            self.assertIsNone(edit_request(text), text)

    def test_grid_headings_and_duplicates_are_not_values(self):
        columns = '\n'.join(f't{i} field "{a}" = "{v}"' for i, (a, v) in enumerate(
            [("A1", "Capacity"), ("B1", "2025"), ("A2", "18"), ("B2", "4")]))
        self.assertFalse(find(Edit("capacity", "30"), columns))
        twice = ('t1 field "Z2" = "Capacity"\nt2 field "AA2" = "18"\n'
                 't3 field "Z5" = "Capacity"\nt4 field "AA5" = "9"')
        self.assertEqual([t.value for t in find(Edit("capacity", "30"), twice)], ["18", "9"])
        self.assertFalse(find(Edit("name", "Ada"), 't1 field "Name" = "Bob" [disabled]'))
        self.assertFalse(find(Edit("name", "Ada"), 'e1 secure "Name" = ••••'))

    def test_text_replacement_must_select_one_passage(self):
        edit = Edit("room", "Studio B")
        repeated = find(edit, r't1 textarea = "Studio A opens at 9\nRoom: Studio A"')[0]
        self.assertEqual(repeated.steps, ('select-text t1 "Room: Studio A"', 'paste t1 "Room: Studio B"'))
        unclear = find(edit, r't1 textarea = "Room: Studio A\nOld Room: Studio A"')
        self.assertFalse(fits(edit, unclear[0]))
        self.assertFalse(find(edit, 't1 textarea = "Room: Studio A\\n…" (900 chars)'))

    def test_review_words_hide_nothing(self):
        outline = '  b3 button "Send"\n  t1 textarea = "Hi"\n  t2 field "Name" = "Ada"'
        for step, words in {
            "click b3": "Click “Send”?",
            'set t2 "Bob Ray"': "Set “Name” to “Bob Ray”?",
            'type t1 "Hello"': "Type “Hello” in the text?",
            'click button "Save"': "Click “Save”?",
            "menu File > Save As…": "Choose File > Save As…?",
            "click b9": "click b9",
            'set t2 "a\\nb"': 'set t2 "a\\nb"',
            "drag b3 to t1": "drag b3 to t1",
        }.items():
            self.assertEqual(explain(step, outline), words)
        self.assertEqual(explain('type "Hi"', outline), "Type “Hi”?")
        self.assertEqual(explain('type "Hi"', outline, 'select-text t1 "Yo"'), "Replace “Yo” with “Hi”?")
        self.assertEqual(explain('type "Hi"', outline, "click b3"), "Type “Hi”?")
        long = "x" * 400
        self.assertIn(long, explain(f'set t2 "{long}"', outline))

    def test_receipts_become_a_reason(self):
        text = "# 0/1 steps\n# stopped at step 1 (`click b1`): not found: no element b1\n# no visible change"
        self.assertEqual(problem(text), "No element b1")
        self.assertNotIn("#", problem("# 1/3 steps"))
