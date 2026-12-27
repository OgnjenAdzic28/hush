import unittest
import unittest.mock
from goals import solve, Blocked
from paired import pairs, qualify


class Comparison(unittest.TestCase):
    def screen(self, selected):
        return '# Workspace · window "Settings" 300x200\ne1 tabs\n' + "\n".join(
            f'  p{i} tab "{name}"' + (" [selected]" if name == selected else "")
            for i, name in enumerate("ABC", 1)
        )

    def test_direct_checks_every_selection_and_plan_must_skip_nothing(self):
        task = ["visit_restore", "B", "C"]
        initial = self.screen("A")
        start = qualify(task, initial)
        self.assertEqual(start, ("Settings", ["A", "B", "C", "A"]))
        for failure in ["", "plan", "act"]:

            def trial(events, verb, *args):
                events.append(verb)
                if verb == "observe":
                    return initial
                if verb == "plan":
                    self.assertEqual(list(args[2:]), [f'select tab "{s}"' for s in "BCA"])
                    return (
                        f"# 3/3 steps verified · {int(failure == verb)} already satisfied\n" + initial
                    )
                return self.screen("A" if failure == verb else "ABC"[int(args[-1][-1]) - 1])

            out = []
            pairs(trial, task, None, start, out)
            if not failure:
                self.assertEqual(len(out), 12)
                self.assertTrue(all(v["completed"] for v in out))
                self.assertEqual([len(v["events"]) for v in out[:4]], [5, 3, 3, 5])
            else:
                self.assertFalse(out[-1]["completed"])
                self.assertEqual(len(out), 1 if failure == "act" else 2)

    def test_track_is_added_and_undone(self):
        initial = 'e1 text "Track 1"\nb1 button "Add Track"\nb2 button "Undo"'
        edited = initial + '\ne2 text "Track 2"'
        screens = iter([initial, edited, initial])
        solve(lambda verb, *a: next(screens) if verb == "observe" else "", ["track", "Track"])
        with self.assertRaises(Blocked):
            solve(lambda *a: initial + "\ne3 dialog", ["track", "Track"])

    def test_calculator_pairs_must_begin_and_end_on_identical_values(self):
        from paired import arithmetic

        keys = "0123456789+*="
        ui = (
            'e1 window\n  e2 window "{}"\n'
            + "\n".join(f'b{i} button "{s}"' for i, s in enumerate(keys))
            + '\nb21 button "AC"'
        )
        task = ["math", "13", "+", "2", "15", "*", "2", "30"]
        for fail in ["", "clear", "second"]:
            self.value = "30"

            def invoke(events, verb, *args):
                events.append((verb, args))
                if verb == "observe":
                    return ui.format(self.value)
                if args == ("click b21",):
                    self.value = "3" if fail == "clear" else "0"
                elif args[0].startswith("type "):
                    self.assertEqual(args[-1], "key Return")
                    self.assertEqual(args[0], 'type "13+2"' if self.value == "0" else 'type "*2"')
                    self.value = "15" if self.value == "0" or fail == "second" else "30"
                else:
                    self.value = "15" if self.value == "0" else "30"
                return ""

            out = []
            with unittest.mock.patch("goals.monotonic", side_effect=range(0, 999, 2)):
                arithmetic(invoke, task, None, ("ui", [("window", "e1", "0")]), out)
            self.assertEqual(len(out), {"": 12, "clear": 1, "second": 2}[fail])
            self.assertEqual(out[-1]["completed"], not fail)
