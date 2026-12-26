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
        self.sheet = "Workshop.xlsx"
        self.hidden = False
        self.busy = 0
        self.selected = None
        self.acts = []
        self.before_read = self.moved = lambda: None
        self.broken = set()

    async def call(self, name, app, steps=(), **_):
        await asyncio.sleep(0)
        if app not in self.running:
            raise ValueError(f"not found: {app} isn't running")
        if app in self.broken:
            raise ValueError(f"failed: {app} didn't answer in time")
        if name == "observe":
            self.before_read()
            if app == "TextEdit":
                return NOTICE.replace("{room}", self.room)
            return SHEET.replace("Workshop.xlsx", self.sheet).replace("{capacity}", self.capacity).replace(
                "{left}", str(int(self.capacity) - 16))
        self.acts.append((app, *steps))
        if self.busy:
            self.busy -= 1
            raise ValueError(f"unsupported: Hush Voice task 1 is acting on this {app} window (last step 1 s ago)")
        if steps == ["lane"]:
            self.hidden = False
            self.moved()
            return "# 1/1 steps · ok"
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

    async def test_without_a_planner_only_a_full_request_picks_another_target(self):
        self.runner.planner = None
        again = "Repeat the full request with the exact label and new value."
        job = await self.say("Set the budget to 30")
        self.assertEqual(job.note, "I can’t find one “budget” to change in LibreOffice or TextEdit. " + again)
        job = await self.say("capacity")
        self.assertEqual((job.id, job.state, job.note), (1, "paused", again))
        self.assertFalse(self.desktop.acts, "A label alone never reuses the earlier value")
        job = await self.say("Set the capacity to 30")
        self.assertEqual((job.id, job.state, self.desktop.capacity), (2, "done", "30"))
        self.assertEqual(self.desktop.acts, [("LibreOffice", 'set field "B3" "30"')])

    async def test_a_result_carries_its_evidence_apart_from_the_note(self):
        async def plan(job, apps):
            return {"app": "TextEdit", **({"done": "Read window", "evidence": "Studio A"}
                                          if job.history else {"read": True})}

        self.runner.planner = plan
        await self.say("Read the notice")
        row = self.events[-1]["jobs"][0]
        self.assertEqual((row["note"], row["verified"], row["evidence"]), ("Read window", True, "Studio A"))
        self.assertTrue(all("evidence" not in e["jobs"][0] for e in self.events
                            if not e["jobs"][0]["verified"]))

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
        self.assertEqual(self.desktop.acts[1:], [
            ("LibreOffice", "lane"), ("LibreOffice", 'set field "B3" "30"')])

    async def test_a_value_that_changed_during_a_wait_or_move_is_never_written(self):
        def change():
            self.desktop.capacity = "20"

        self.desktop.hidden, self.desktop.moved = True, change
        # The new value still fits the request, so it is resolved again, not reused.
        self.assertEqual((await self.say("Set the capacity from 18 to 30")).state, "paused")
        self.assertEqual((self.desktop.capacity, self.desktop.acts[-1]), ("20", ("LibreOffice", "lane")))
        self.desktop.capacity, self.desktop.busy, sent = "18", 1, len(self.desktop.acts)
        self.desktop.before_read = lambda: change() if len(self.desktop.acts) > sent else None
        self.assertEqual((await self.say("Set the capacity from 18 to 30")).state, "paused")
        self.assertEqual((self.desktop.capacity, len(self.desktop.acts)), ("20", sent + 1))

    async def test_an_app_that_could_not_be_read_prevents_the_change(self):
        self.desktop.broken = {"TextEdit"}
        self.assertEqual((await self.say("Set the capacity to 30")).note, "Which one?")
        self.runner.planner = None
        job = await self.say("Set the capacity to 30")
        self.assertEqual((job.state, job.note),
                         ("failed", "Couldn’t read all of TextEdit, so nothing was changed."))
        self.assertFalse(self.desktop.acts)

    async def test_only_a_recent_question_takes_a_short_answer(self):
        async def fail(job, apps):
            return {"app": "TextEdit", "done": "Finished", "evidence": "nowhere"}

        job = await self.say("Update the notice")
        job.asked -= 31
        await self.say("the workshop one")
        self.assertEqual((job.revision, self.board.serial), (0, 2))
        self.runner.planner = fail
        job = await self.say("Update the notice")
        self.assertEqual((job.state, job.asked), ("paused", None))
        await self.say("the workshop one")
        self.assertEqual((job.revision, self.board.serial), (0, 4))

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

    def plan(self, *steps, app="TextEdit"):
        """Read, then propose each step in turn."""
        async def plan(job, apps):
            if not job.history:
                return {"app": app, "read": True}
            return {"app": app, "step": steps[len(job.steps)]}

        self.runner.planner = plan

    async def approve(self, job):
        self.board.submit(f"approve {job.id}")
        await asyncio.wait_for(asyncio.gather(job.task, return_exceptions=True), 2)
        await asyncio.sleep(0)

    async def test_every_planned_step_needs_its_own_click(self):
        self.plan('select-text t1 "Studio A"', "wait 1", 'type "Studio C"')
        job = await self.say("Move the workshop somewhere bigger")
        self.assertEqual((job.state, job.note), ("review", "Select “Studio A” in the text?"))
        self.assertFalse(self.desktop.acts, "Selecting first would reserve the window")
        row = self.events[-1]["jobs"][0]
        self.assertEqual((row["app"], row["window"], row["step"]),
                         ("TextEdit", "Notice", 'select-text t1 "Studio A"'))
        for yes in ("Yes", "Do it", "go ahead"):
            with self.assertRaisesRegex(ValueError, "Click Do it"):
                await self.say(yes)
        await self.approve(job)
        self.assertEqual((job.state, job.note, len(self.desktop.acts)), ("review", "wait 1", 1))
        await self.approve(job)
        # The selection may be gone by now, so the words do not promise it.
        self.assertEqual((job.state, job.note),
                         ("review", "Type “Studio C” at the cursor, over any selected text?"))
        self.assertEqual((await self.say("No")).state, "stopped")
        self.assertEqual((len(self.desktop.acts), self.desktop.room), (2, "Studio A"))

    async def test_a_reviewed_replacement_selects_its_text_again(self):
        self.plan('select-text t1 "Studio A"', 'paste t1 "Studio C"', "wait 1")
        job = await self.say("Move the workshop somewhere bigger")
        await self.approve(job)
        self.assertEqual(job.note, "Replace “Studio A” with “Studio C” in the text?")
        self.desktop.selected = "Print workshop"  # The user clicked elsewhere.
        await self.approve(job)
        self.assertEqual(self.desktop.room, "Studio C")
        self.assertEqual(self.desktop.acts[-1],
                         ("TextEdit", 'select-text t1 "Studio A"', 'paste t1 "Studio C"'))
        self.assertEqual([s["step"] for s in job.steps][1:], ['paste t1 "Studio C"'])

    async def test_an_approved_step_waits_then_checks_the_window_again(self):
        self.plan('set field "B3" "30"', "wait 1", app="LibreOffice")
        job = await self.say("Make room for more people")
        self.desktop.busy = 1
        self.desktop.before_read = lambda: self.desktop.acts and setattr(self.desktop, "sheet", "Other.xlsx")
        await self.approve(job)
        self.assertEqual((job.state, self.desktop.capacity, len(self.desktop.acts)), ("review", "18", 1))
        self.assertIn("The window changed", job.note)
        self.assertEqual(self.events[-1]["jobs"][0]["window"], "Other.xlsx")
        await self.approve(job)
        self.assertEqual(self.desktop.capacity, "30")

    async def test_a_review_never_borrows_labels_from_another_app(self):
        async def plan(job, apps):
            if not job.history:
                return {"app": "LibreOffice", "read": True}
            return {"app": "TextEdit", "step": 'set t9 "gone"'}

        self.runner.planner = plan
        job = await self.say("Clear it")
        self.assertEqual((job.state, job.note), ("review", 'set t9 "gone"'))
        self.assertEqual(self.events[-1]["jobs"][0]["window"], "Notice")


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
        hidden = find(Edit("name", "Ada"), 't1 field "Name" = "Bob"\nt2 field "Name" = "B…" (900 chars)')
        self.assertEqual([bool(t.steps) for t in hidden], [True, False], "Still ambiguous")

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
            'type t1 "Hello"': "Type “Hello” in the text, over any selected text?",
            'paste t2 "x"': "Insert “x” in “Name”, over any selected text?",
            'click button "Save"': "Click “Save”?",
            "menu File > Save As…": "Choose File > Save As…?",
            "click b9": "click b9",
            'set t2 "a\\nb"': "Set “Name” to “a\nb”?",
            'click button[2] "Send"': "Click “Send” (2)?",
            "drag b3 to t1": "drag b3 to t1",
        }.items():
            self.assertEqual(explain(step, outline), words)
        self.assertEqual(explain("click b3", outline + '\n  b4 button "Send"'), "Click “Send” (b3)?")
        self.assertEqual(explain('type "Hi"', outline), "Type “Hi” at the cursor, over any selected text?")
        self.assertEqual(explain('type "Hi"', outline, 'select-text t1 "Yo"'), "Replace “Yo” with “Hi”?")
        self.assertEqual(explain('type "Hi"', outline, r'select-text t1 "a\nb"'),
                         "Replace “a\nb” with “Hi”?")
        self.assertEqual(explain('paste t2 "Hi"', outline, 'select-text t1 "Yo"'),
                         "Insert “Hi” in “Name”, over any selected text?")
        long = "x" * 400
        self.assertIn(long, explain(f'set t2 "{long}"', outline))

    def test_receipts_become_a_reason(self):
        text = "# 0/1 steps\n# stopped at step 1 (`click b1`): not found: no element b1\n# no visible change"
        self.assertEqual(problem(text), "No element b1")
        self.assertNotIn("#", problem("# 1/3 steps"))
