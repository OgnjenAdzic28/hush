import unittest

from reading import menus, parse, title


class Reading(unittest.TestCase):
    def test_states(self):
        text = '# Reader · window "New" 800x420 · focus t1\n  i1 row "Label" [selected, collapsed]\n  t1 search = ""\n  b1 button "New" [disabled]\n  v1 seen "Label"'
        row, search, button, image = list(parse(text))
        self.assertTrue(row.selected)
        self.assertFalse(button.enabled)
        self.assertEqual(search.value, "")
        self.assertFalse(image.selected)
        self.assertEqual(title(text), "New")

    def test_commands(self):
        self.assertEqual(
            list(menus("File: New… [cmd+n] · Open… (off) · Close [cmd+w]")),
            [("File", "New…"), ("File", "Close")],
        )
