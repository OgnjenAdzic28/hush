import unittest
import numpy as np
from hush_voice.speech import BLOCK, Gate, Speech

quiet = np.zeros(BLOCK, dtype=np.float32)
voice = np.full(BLOCK, 0.1, dtype=np.float32)


class Audio(unittest.TestCase):
    def test_no_inference_for_idle_or_click(self):
        gate = Gate()
        for frame in [quiet] * 1000 + [voice] + [quiet] * 40:
            self.assertIsNone(gate.feed(frame))
        self.assertEqual(Speech.__new__(Speech).transcribe(quiet), "")

    def test_preroll_and_two_commands(self):
        chunks = []
        gate = Gate()
        for frame in (
            [quiet] * 25 + [voice] * 5 + [quiet] * 21 + [voice] * 6 + [quiet] * 20
        ):
            result = gate.feed(frame)
            if result is not None:
                chunks.append(result)
        self.assertEqual([np.count_nonzero(c) for c in chunks], [5 * BLOCK, 6 * BLOCK])
        self.assertTrue(np.all(chunks[0][: 9 * BLOCK] == 0))

    def test_no_partial_dispatch(self):
        gate = Gate()
        with self.assertRaises(ValueError):
            for _ in range(941):
                gate.feed(voice)
        for f in [voice] * 30 + [quiet] * 20:
            self.assertIsNone(gate.feed(f))

    def test_speech_context_does_not_force_english_or_rewrite_predictions(self):
        from unittest.mock import patch

        with patch("faster_whisper.WhisperModel") as constructor:
            transcribe = constructor.return_value.transcribe
            transcribe.return_value = ([], None)
            for model, language, english in (
                ("base.en", None, True),
                ("turbo", "en", True),
                ("turbo", "fr", False),
                ("turbo", None, False),
            ):
                speech = Speech(model, language)
                self.assertEqual(speech.transcribe(voice), "")
                self.assertEqual(
                    bool(transcribe.call_args.kwargs["initial_prompt"]), english
                )

    def test_unavailable_accelerator_retries_locally_once(self):
        from unittest.mock import patch

        with patch("faster_whisper.WhisperModel") as constructor:
            speech = Speech("base.en", accelerate=False)
            speech.metal = True
            constructor.return_value.transcribe.side_effect = [RuntimeError(), ([], None)]
            self.assertEqual(speech.transcribe(voice), "")
            self.assertFalse(speech.metal)
            self.assertTrue(constructor.call_args.kwargs["local_files_only"])
            self.assertEqual(constructor.call_args.kwargs["device"], "cpu")
