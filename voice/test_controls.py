import unittest

from hush_voice.board import Board, Job, classify


class TaskControls(unittest.TestCase):
    def test_transcription_pauses(self):
        for command, verb, task in (
            ("Stop task. Three.", "stop", 3),
            ("Pause. Task four.", "pause", 4),
            ("Resume task, 12.", "resume", 12),
            ("Cancel task: Two!", "stop", 2),
        ):
            with self.subTest(command=command):
                self.assertEqual(classify(command), (verb, task, ""))

    def test_ambiguous_target_or_extra_clause(self):
        for command in ("Stop task. Read.", "Pause. That.", "Stop task. 2 and 3."):
            with self.subTest(command=command), self.assertRaises(ValueError):
                classify(command)

    def test_spoken_approval_remains_blocked(self):
        board = Board(None, lambda event: None)
        board.jobs[1] = Job(1, "Check Mail", state="review")
        with self.assertRaisesRegex(ValueError, "by hand"):
            board.submit("Approve task. One.", spoken=True)
        self.assertFalse(board.jobs[1].approved)
