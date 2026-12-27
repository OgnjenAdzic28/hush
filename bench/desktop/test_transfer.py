import unittest
from guest import Blocked
from run import safe_read
from transfer import Transfer


class TransferChecks(unittest.TestCase):
    def run_case(self, task, screens):
        seen = iter(screens)

        def reply(verb, *args):
            return "# 1/1 steps" if verb == "act" else next(seen)

        actor = Transfer(reply, str, [])
        actor.execute(task)
        return [e["steps"][-1] for e in actor.events if e["verb"] == "act"]

    def test_popups_may_also_expose_menus(self):
        view = 'p1 popup "Scale" = "A"\n  p2 popup = "A"\n    m1 menu\n  m2 menu'
        self.run_case(
            {"kind": "choice", "options": ["A", "B"]}, [view, view.replace('"A"', '"B"'), view]
        )

    def test_restore_options_even_if_preview_persists(self):
        before = 'e1 list\n  b1 button "Rain"\n  b2 button "Snow"\ne2 text "Weather"\nt1 search = ""'
        visible = before.replace('  b1 button "Rain"\n', "").replace('""', '"Snow"')
        restored = before.replace("Weather", "Winter")
        task = {"kind": "filter", "target": "Snow"}
        self.run_case(task, [before, visible, restored])
        with self.assertRaises(Blocked):
            self.run_case(task, [before, visible, restored.replace("Rain", "Fog")])

    def test_category_must_change_actual_choices(self):
        before = 'e1 tree\n  b1 button "All tools" [selected]\n  b2 button "Paint tools"\ne2 list\n  b3 button "Paint bucket"\n  b4 button "Eraser"'
        shown = before.replace(" [selected]", "").replace('Paint tools"', 'Paint tools" [selected]')
        task = {"kind": "filter", "target": "Paint"}
        self.run_case(task, [before, shown.split("\n  b4")[0], before])
        with self.assertRaises(Blocked):
            self.run_case(task, [before, shown, before])

    def test_dimensions_must_coexist_before_cancelling(self):
        before = 'e1 dialog "New"\n  t1 field "Width" = "3 px"\n  t2 field "Height" = "5 px"\n  b1 button "Cancel"'
        width = before.replace("3 px", "4 px")
        height = width.replace("5 px", "6 px")
        task = {"kind": "dimensions", "size": {"Width": 4, "Height": 6}}
        self.assertEqual(self.run_case(task, [before, width, height, "e1 window"])[-1], "click b1")
        with self.assertRaises(Blocked):
            self.run_case(task, [before, width, height.replace("4 px", "8 px")])

    def test_device_detail_never_leaves_the_guest(self):
        for window in ["Audio Devices", "MIDI Studio", "Specific device name"]:
            frame = f'# Utility · window "{window}" 820x550\nt1 text "Identifier: 21"'
            result = safe_read("Audio MIDI Setup", frame)
            self.assertNotIn("Identifier", result)
            self.assertNotIn("Specific device", result)

    def test_headed_tool_requires_verified_transitions(self):
        before = 'c1 checkbox "Pick" = on\nc2 checkbox "Crop tool" = off'
        after = before.replace("on", "tmp").replace("off", "on").replace("tmp", "off")
        task = {"kind": "tools", "choices": ["Crop", "Pick"]}
        self.run_case(task, [before, after, before])
        with self.assertRaises(Blocked):
            self.run_case(task, [before, before])

    def test_only_hide_a_view_shown_by_this_attempt(self):
        task = {"kind": "windows", "views": ["Grid", "Canvas"]}
        home = '# Utility · window "Canvas" 800x600'
        view = '# Utility · window "Grid" 800x600'
        close = "Window: Hide Grid · Canvas"
        states = [home, "Window: Show Grid · Canvas", view, close, home]
        self.assertEqual(
            self.run_case(task, states), ["menu Window > Show Grid", "menu Window > Hide Grid"]
        )
        states[1] = "Window: Grid · Canvas"
        self.assertEqual(self.run_case(task, states), ["menu Window > Grid", "menu Window > Canvas"])
