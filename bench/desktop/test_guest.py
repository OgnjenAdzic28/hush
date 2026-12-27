import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from guest import Desktop
from run import safe_read


class Isolation(unittest.TestCase):
    def test_personal_machine_cannot_launch_or_probe(self):
        with patch.dict(os.environ, {}, clear=True), patch("guest.subprocess.run") as run:
            with self.assertRaises(SystemExit):
                Desktop()
            run.assert_not_called()

    def test_self_hosted_is_not_disposable(self):
        env = {
            "GITHUB_ACTIONS": "true",
            "RUNNER_ENVIRONMENT": "self-hosted",
            "RUNNER_OS": "macOS",
            "GITHUB_RUN_ID": "100",
            "GITHUB_WORKSPACE": "/Users/runner/work/hush/hush",
            "RUNNER_TEMP": "/Users/runner/work/_temp",
        }
        with (
            patch.dict(os.environ, env, clear=True),
            patch("guest.sys.platform", "darwin"),
            patch("guest.Path.home", return_value=Path("/Users/runner")),
            patch("guest.Path.cwd", return_value=Path(env["GITHUB_WORKSPACE"])),
            patch("guest.subprocess.run") as run,
        ):
            with self.assertRaises(SystemExit):
                Desktop()
            run.assert_not_called()

    def test_replaced_process_gets_no_commands_or_signals(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "Sample.app"
            (bundle / "Contents").mkdir(parents=True)
            (bundle / "Contents/Info.plist").write_bytes(
                b"<plist><dict><key>CFBundleExecutable</key><string>Sample</string></dict></plist>"
            )
            guest = Desktop.__new__(Desktop)
            guest._run = Mock(return_value='# opened Sample in the background · window "Home"')
            with (
                patch("guest.processes", side_effect=[set(), {"21"}, {"29"}, {"29"}]),
                patch("guest.marked", side_effect=[True, False]),
                patch("guest.os.kill") as kill,
            ):
                with self.assertRaisesRegex(SystemExit, "Discard"), guest.launch(bundle) as call:
                    call("observe", "--full")
                kill.assert_not_called()
                self.assertEqual([x.args[0] for x in guest._run.call_args_list], ["open"])

    def test_unowned_instance_aborts_before_launch(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("guest.processes", return_value={"137"}),
            patch("guest.os.kill") as kill,
        ):
            bundle = Path(tmp) / "Sample.app"
            (bundle / "Contents").mkdir(parents=True)
            (bundle / "Contents/Info.plist").write_bytes(
                b"<plist><dict><key>CFBundleExecutable</key><string>Sample</string></dict></plist>"
            )
            guest = Desktop.__new__(Desktop)
            guest._run = Mock()
            with self.assertRaisesRegex(SystemExit, "running target"), guest.launch(bundle):
                self.fail("unexpected launch")
            guest._run.assert_not_called()
            kill.assert_not_called()

    def test_hardware_report_keeps_only_exact_category_lines(self):
        screen = (
            '# Report "Personal device"\n  i1 row "Memory" [selected]\n'
            '  t2 text "Graphics/Displays" = "device identifier"\n'
            '  i3 row "Serial Number" = "sample"'
        )
        self.assertEqual(safe_read("System Information", screen), '  i1 row "Memory" [selected]')


if __name__ == "__main__":
    unittest.main()
