import unittest

from bounds import target


class Native(unittest.TestCase):
    def test_hit_requires_the_same_live_window_and_fully_visible_uncovered_tool(self):
        item = 'c1 checkbox "Shape Tool (S): Draw" = off'
        view = '# Paint · window "New" 240x320\n' + item
        mark = {"ref": "c1", "line": item, "frame": [15, 6, 20, 20]}
        data = {
            "version": 1,
            "app": "Paint",
            "title": "New",
            "window_points": [240, 320],
            "elements": [mark],
        }
        self.assertEqual(target(view, "c1", data), "25,16")
        quoted = view.replace('"New"', r'"New \"drawing\""')
        self.assertEqual(target(quoted, "c1", dict(data, title='New "drawing"')), "25,16")
        overlay = {"ref": "b2", "line": 'b2 button "Quit"', "frame": [20, 5, 65, 20]}
        for wrong in [
            dict(data, title="Other"),
            dict(data, window_points=[400, 320]),
            dict(data, elements=[mark, overlay]),
            dict(data, elements=[dict(mark, line=item.replace("off", "on"))]),
            dict(data, elements=[dict(mark, frame=[231, 6, 20, 20])]),
            dict(data, elements=[dict(mark, frame=None)]),
        ]:
            with self.assertRaises(ValueError):
                target(view, "c1", wrong)
        with self.assertRaises(ValueError):
            target("# Paint has a newer window in front, ...\n" + view, "c1", data)
