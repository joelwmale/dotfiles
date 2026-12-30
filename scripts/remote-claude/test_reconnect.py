import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import subprocess
import reconnect


@patch("reconnect.time.sleep")
class Reconnect(unittest.TestCase):
    @patch("reconnect.attach", side_effect=[255, 0])
    def test_prompt_only_once(self, attach, sleep):
        self.assertEqual(
            reconnect.connect(
                ["ssh", "host"], "cc-test", "claude", start=True, args=["hello"]
            ),
            0,
        )
        self.assertEqual(
            [c.args[0][-1] for c in attach.call_args_list],
            [
                "cloud-session cc-test start claude hello",
                "cloud-session cc-test resume claude",
            ],
        )

    @patch("reconnect.attach", side_effect=[255, 42])
    def test_missing_after_drop(self, attach, sleep):
        with self.assertRaisesRegex(RuntimeError, "ended"):
            reconnect.connect(["ssh", "host"], "cc-test", "codex")

    def test_git_problem_is_for_this_project_only(self, sleep):
        text = "cc-other-1 History diverged\ncc-test-12 Missing\ncc-test-1 Moved"
        self.assertEqual(reconnect.git_problem(text, "cc-test-1"), "Moved")
        self.assertEqual(reconnect.git_problem(text, "cc-test"), "")

    @patch("reconnect.attach", return_value=255)
    def test_changed_branch(self, attach, sleep):
        with self.assertRaisesRegex(RuntimeError, "Checkout"):
            reconnect.connect(
                ["ssh", "host"], "cc-test", "claude", guard=iter([True, False]).__next__
            )
        attach.assert_called_once()

    @patch(
        "reconnect.sp.run",
        side_effect=[subprocess.CalledProcessError(1, "flush"), None],
    )
    def test_flush(self, run, sleep):
        reconnect.flush("test", lambda: None)
        self.assertEqual(run.call_count, 2)

    @patch("reconnect.sp.run")
    def test_conflict(self, run, sleep):
        def stop():
            raise RuntimeError("conflict")

        with self.assertRaisesRegex(RuntimeError, "conflict"):
            reconnect.flush("test", stop)
        run.assert_not_called()

    def test_tab_is_named_after_the_project(self, _):
        with tempfile.TemporaryDirectory() as folder, patch(
            "reconnect.BASE", Path(folder)
        ):
            card = dict(key="cc-web-1", project="Kindy\033 Web", branch="master")
            (Path(folder) / "board.json").write_text(json.dumps(dict(cards=[card])))
            title = reconnect.tab_title("cc-web-1")
            self.assertEqual(title, "\033]0;Kindy Web master (server)\007")
            self.assertIn("rethread", reconnect.tab_title("cc-rethread-a72802f0b05e"))


if __name__ == "__main__":
    unittest.main()
