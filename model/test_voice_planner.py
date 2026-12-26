"""Exercise the optional Voice planner without access to any apps."""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, main
from unittest.mock import AsyncMock

from voice_planner import local_first, proposal


def view(amount=100, step=None, *, name="Map", extra=""):
    return {
        "app": "Viewer",
        "step": step,
        "outline": (
            f'# Viewer · window "{name}" 480x320\n'
            f'e1 window "{name}"\n'
            '  b1 button "Zoom In"\n'
            '  b2 button "Zoom Out"\n'
            f'  t1 field "Zoom" = "{amount}%"\n'
            + extra
        ),
    }


class VoicePlanner(IsolatedAsyncioTestCase):
    def test_one_explicit_command_and_a_positive_readback(self):
        apps = ["Viewer"]
        self.assertEqual(proposal("Zoom in", apps, []), {"app": "Viewer", "read": True})
        self.assertEqual(proposal("Please press Zoom In.", apps, [view()]),
                         {"app": "Viewer", "step": 'click button "Zoom In"'})
        after = view(85, 'click button "Zoom Out"')
        self.assertEqual(proposal("Zoom out", apps, [view(), after]), {
            "app": "Viewer", "window": "Map", "done": "Zoom is now 85%.", "evidence": 'field "Zoom" = "85%"',
        })

    def test_no_receipt_alone_or_unrelated_change_can_finish_a_task(self):
        for row in (view(110), view(110, "click b2"), view(90, "click b1"),
                    view(100, "click b1"), view(110, "click b1", name="Other")):
            self.assertIsNone(proposal("Zoom in", ["Viewer"], [view(), row]))

    def test_turn_exactly_one_page(self):
        def page(n, step=None):
            row = view(n, step)
            row["outline"] = (row["outline"].replace("Zoom In", "Next Page")
                              .replace("Zoom Out", "Previous Page").replace("Zoom", "Page").replace("%", ""))
            return row

        self.assertIn("done", proposal("Next page", ["Viewer"], [page(2), page(3, "click b1")]))
        self.assertIn("done", proposal("Previous page", ["Viewer"], [page(3), page(2, "click b2")]))
        self.assertIsNone(proposal("Next page", ["Viewer"], [page(2), page(4, "click b1")]))

    def test_abstain_on_an_unsafe_or_incomplete_view(self):
        for row in (view(extra='  b7 button "Zoom In" [disabled]\n'),
                    view(extra='  t3 field "Zoom" = "85%"\n'),
                    view(extra='  e2 dialog "Alert"\n'), view(extra='… 30 more\n'),
                    view(extra='  t3 field "Notes" = "' + "a" * 9000 + '"\n')):
            self.assertIsNone(proposal("Zoom in", ["Viewer"], [row]))
        for words in ("Don't zoom in", "Click Publish", "Click Send", "Zoom in if possible",
                      "Zoom in and also set margin to 6", "Press Next Page"):
            self.assertIsNone(proposal(words, ["Viewer"], [view()]))

    async def test_only_a_bounded_preview_and_no_second_click(self):
        fallback = AsyncMock(return_value={"ask": "Clarify"})
        planner = local_first(fallback)
        draft = SimpleNamespace(goal="Please click Zoom In", previous_question=None,
                                history=[view()], listening=True)
        self.assertEqual(await planner(draft, ["Viewer"]), {"ask": "Clarify"})
        draft.goal += " and also"
        self.assertEqual((await planner(draft, ["Viewer"]))["step"], 'click button "Zoom In"')
        draft.goal += " set the margin"
        self.assertEqual((await planner(draft, ["Viewer"]))["step"], 'click button "Zoom In"')
        draft.dispatched, draft.performed = True, []
        job = SimpleNamespace(goal="Zoom in", previous_question=None, history=[view(120)], draft=draft)
        self.assertIn("ask", await planner(job, ["Viewer"]))
        draft.performed.append({"app": "Viewer", "window": "Map", "step": "click b1"})
        self.assertIn("done", await planner(job, ["Viewer"]))
        fallback.assert_awaited_once()

    def test_no_unrelated_or_retracted_partial_action(self):
        for suffix in ("if possible", "click another button", "set X no wait", "actually stop"):
            self.assertIsNone(proposal("Zoom out and also " + suffix, ["Viewer"], [view()], listening=True))

    async def test_send_the_general_planner_the_original_job(self):
        fallback = AsyncMock(return_value={"ask": "Which page?"})
        job = SimpleNamespace(goal="Read the map", history=[view()], previous_question=None,
                              draft=SimpleNamespace(dispatched=True))
        self.assertEqual(await local_first(fallback)(job, ["Viewer"]), {"ask": "Which page?"})
        fallback.assert_awaited_once_with(job, ["Viewer"])

    async def test_agent_can_finish_an_action_the_local_planner_declined(self):
        step = {"app": "Viewer", "step": "click b1"}
        done = {"app": "Viewer", "done": "Map is larger"}
        fallback = AsyncMock(side_effect=[step, done])
        planner = local_first(fallback)
        first = view()
        first["outline"] = first["outline"].replace('field "Zoom"', 'field "Scale"')
        job = SimpleNamespace(goal="Zoom in", history=[first], previous_question=None)
        self.assertEqual(await planner(job, ["Viewer"]), step)
        job.history.append(view(110, "click b1"))
        self.assertEqual(await planner(job, ["Viewer"]), done)
        self.assertEqual(fallback.await_count, 2)

    async def test_unverified_local_click_never_reaches_the_agent(self):
        fallback = AsyncMock()
        planner = local_first(fallback)
        job = SimpleNamespace(goal="Zoom in", history=[view()], previous_question=None)
        self.assertIn("step", await planner(job, ["Viewer"]))
        job.history.append(view(100, "click b1"))
        self.assertIn("ask", await planner(job, ["Viewer"]))
        fallback.assert_not_awaited()


if __name__ == "__main__":
    main()
