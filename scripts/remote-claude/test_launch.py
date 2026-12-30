from unittest import TestCase
from unittest.mock import patch
from dashboard import launch


class Launch(TestCase):
    def setUp(self):
        launch.pending.clear()
        self.key = "cc-test"
        self.info = ("%3", "321", "0", "claude")

    @patch("dashboard.launch.sp.run")
    @patch("dashboard.launch.trust_prompt", return_value=True)
    @patch("dashboard.launch.board.bridge_id", return_value=None)
    @patch("dashboard.launch.pane_info")
    @patch("dashboard.launch.validate")
    def test_trust_is_explicit(self, validate, info, bridge, prompt, run):
        validate.return_value = self.key
        info.side_effect = [None] + [self.info] * 5
        result = launch.dispatch(dict(action="start"))
        self.assertEqual(result["state"], "trust")
        self.assertEqual(launch.dispatch(dict(action="start")), result)
        with self.assertRaises(ValueError):
            launch.dispatch(dict(action="trust", challenge="bad"))
        run.assert_called_once()
        launch.dispatch(dict(action="trust", challenge=result["challenge"]))
        self.assertEqual(run.call_args.args[0][-2:], ["Down", "Enter"])
        with self.assertRaises(ValueError):
            launch.dispatch(dict(action="trust", challenge=result["challenge"]))

    @patch("dashboard.launch.sp.run")
    @patch("dashboard.launch.board.bridge_id", return_value="session_123456789abc")
    @patch("dashboard.launch.pane_info")
    @patch("dashboard.launch.validate")
    def test_reuse(self, validate, info, bridge, run):
        validate.return_value = self.key
        info.return_value = self.info
        self.assertEqual(launch.dispatch(dict(action="start"))["state"], "ready")
        run.assert_not_called()

    def test_invalid(self):
        with self.assertRaises(ValueError):
            launch.validate({"key": "../test"})


if __name__ == "__main__":
    unittest.main()
