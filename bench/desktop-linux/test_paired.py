import unittest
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
