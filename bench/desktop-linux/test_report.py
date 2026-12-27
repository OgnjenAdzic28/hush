import unittest

from run import decode


class Results(unittest.TestCase):
    def test_accept_one_identified_result_even_with_noisy_children(self):
        record = 'HUSH-RESULT {"package":"p","verified":true}\n'
        self.assertTrue(decode("p", "Registry started\n" + record + "shutdown\n")["verified"])
        for text in (
            "",
            "HUSH-RESULT {",
            record + record,
            record.replace('"p"', '"another"'),
            record.replace("true", '"true"'),
        ):
            self.assertFalse(decode("p", text)["verified"])
