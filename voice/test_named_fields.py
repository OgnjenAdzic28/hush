import unittest

from hush_voice.board import Job
from hush_voice.driver import Runner


class NamedField(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.runner = Runner(["Studio"], automatic=True, factory=lambda _: self)
        self.job = Job(1, "Set the capacity to 30")
        self.names = iter(["Project"] * 3)
        self.acts = []
        self.reads = 0
        self.refuse = self.ignore = self.duplicate = False

    async def call(self, method, **args):
        if method == "act":
            self.acts.append(args)
            if self.refuse:
                raise ValueError("Expected one available native field")
            return "# 1/1 steps"
        self.reads += 1
        window = next(self.names)
        value = "30" if self.acts and not self.ignore else "18"
        return (f'# Studio · window "{window}" 830x700\n'
                '  t1 field "Previous capacity" = "30"\n'
                f'  t2 field "Capacity" = "{value}"\n'
                + ('  t3 field "Capacity" = "18"' if self.duplicate else ""))

    async def test_bind_the_window_and_keep_the_named_step_for_replay(self):
        state, _ = await self.runner.turn(self.job)
        self.assertEqual(state, "done")
        self.assertEqual(self.acts, [{
            "app": "Studio", "window": "Project", "native": True,
            "steps": [{"field": "Capacity", "value": "30"}],
        }])
        self.assertEqual(self.reads, 3)
        self.assertEqual(self.job.steps, [
            {"app": "Studio", "window": "Project", "step": 'set field "Capacity" "30"'}])
        self.assertEqual(self.job.proof["evidence"], 'field "Capacity" = "30"')
        self.assertEqual(self.job.proof["window"], "Project")

    async def test_another_document_with_the_same_field_and_value_is_not_a_match(self):
        self.names = iter(["Original", "Other"])
        state, _ = await self.runner.turn(self.job)
        self.assertEqual(state, "paused")
        self.assertFalse(self.acts)

    async def test_two_fields_prevent_a_write(self):
        self.duplicate = True
        state, _ = await self.runner.turn(self.job)
        self.assertEqual(state, "paused")
        self.assertFalse(self.acts)

    async def test_verify_the_field_even_when_the_receipt_says_success(self):
        self.ignore = True
        with self.assertRaisesRegex(ValueError, "still doesn"):
            await self.runner.turn(self.job)
        self.assertFalse(self.job.proof)

    async def test_another_document_cannot_supply_the_proof(self):
        self.names = iter(["Original", "Original", "Other"])
        with self.assertRaises(ValueError):
            await self.runner.turn(self.job)
        self.assertFalse(self.job.proof)

    async def test_a_refusal_never_retries_as_a_looser_action(self):
        self.refuse = True
        with self.assertRaisesRegex(ValueError, "native field"):
            await self.runner.turn(self.job)
        self.assertEqual(len(self.acts), 1)
        self.assertTrue(self.acts[0]["native"])
        self.assertFalse(self.job.proof)
