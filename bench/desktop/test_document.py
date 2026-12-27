import unittest
from doccontrol import Agent
from guest import Blocked


class Drafts(unittest.TestCase):
    def editor(self, values, *, accept=True):
        def call(verb, *args):
            if verb == "observe":
                value = next(values)
                return '# Editor · window "Untitled" 700x402\n  t1 textarea = "' + value + '"'
            if verb == "act" and accept:
                return "# 1/1 steps · 0.03 s\n"
            return "# 0/1 steps · 0.03 s\n# stopped at step 1"

        return Agent(call, str, [])

    def test_multiline_check_and_ignored_second_write(self):
        request = {"kind": "document", "entry": "new", "drafts": ["a\nb", "a\nc"]}
        trial = self.editor(iter(["", r"a\nb", r"a\nc"]))
        trial.execute(request)
        self.assertEqual(
            [e["steps"][1] for e in trial.events if e["verb"] == "act"],
            [r'set t1 "a\nb"', r'set t1 "a\nc"'],
        )
        with self.assertRaisesRegex(Blocked, "unverified"):
            self.editor(iter(["", r"a\nb", r"a\nb"])).execute(request)

    def test_nonblank_and_failed_edit_stop(self):
        request = {"kind": "document", "entry": "new", "drafts": ["text", "next"]}
        trial = self.editor(iter(["existing"]))
        with self.assertRaisesRegex(Blocked, "blank"):
            trial.execute(request)
        self.assertEqual([e["verb"] for e in trial.events], ["observe"])
        trial = self.editor(iter([""]), accept=False)
        with self.assertRaisesRegex(Blocked, "refused"):
            trial.execute(request)
        self.assertEqual([e["verb"] for e in trial.events], ["observe", "act"])

    def test_prohibited_side_effects_are_never_suggested(self):
        for text in ("License agreement", "Sign in to enable downloads", "Allow access?"):
            read = (
                '# Editor · window "Open" 700x402\n  e1 dialog "'
                + text
                + '"\n  b1 button "Cancel"\n  b2 button "New"'
            )
            trial = Agent(lambda *_: read, str, [])
            with self.assertRaises(Blocked):
                trial.execute({"kind": "document", "entry": "new", "drafts": ["test"]})
            self.assertEqual([e["verb"] for e in trial.events], ["observe"])


if __name__ == "__main__":
    unittest.main()


class Areas(unittest.TestCase):
    def test_check_the_same_focused_document_beside_an_empty_annotation(self):
        def view(text, focus="t2", note=""):
            return (
                f'# Editor · window "Untitled" 800x600\n# menus: Editor · File · focus {focus}\n'
                f't1 textarea "Notes" = "{note}"\nt2 textarea "Draft" = "{text}"'
            )

        request = {"kind": "document", "entry": "new", "drafts": ["draft", "edited"]}

        def trial(*windows):
            views = iter(windows)
            agent = Agent(
                lambda verb, *args: next(views) if verb == "observe" else "# 1/1 steps", str, []
            )
            agent.execute(request)
            return agent

        agent = trial(view(""), view("draft"), view("edited"))
        self.assertEqual(
            [e["steps"][-1] for e in agent.events if e["verb"] == "act"],
            ['set t2 "draft"', 'set t2 "edited"'],
        )
        for drift in (view("", focus="e1"), view("draft", focus="t1"), view("draft", note="changed")):
            with self.assertRaises(Blocked):
                trial(view(""), drift)
