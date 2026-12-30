import copy
import unittest
from pathlib import Path
from unittest.mock import patch
import companion as c
import ghostty_io as io
import reconnect


class Companion(unittest.TestCase):
    @patch("reconnect.time.sleep")
    @patch("reconnect.attach", side_effect=[255] * 100 + [0])
    def test_long_sleep(self, attach, sleep):
        with patch("sys.stderr"):
            self.assertEqual(
                reconnect.connect(
                    ["ssh", "host"], "cc-test", "claude", start=True, args=["hello"]
                ),
                0,
            )
        self.assertEqual(attach.call_count, 101)
        for call in attach.call_args_list[1:]:
            self.assertEqual(call.args[0][-1], "cloud-session cc-test resume claude")

    @patch("ghostty_io.switch")
    def test_picker(self, switch):
        for i in range(1, len(io.SWITCH)):
            x, p = io.translate(b"x" + io.SWITCH[:i], lambda: b"")
            y, p = io.translate(p + io.SWITCH[i:] + io.PASTE, lambda: b"p")
            self.assertEqual((x + y, p), (b"xp", b""))
        self.assertEqual(switch.call_count, len(io.SWITCH) - 1)

    @patch("companion.local", return_value=Path.cwd())
    @patch("companion.ask", return_value=False)
    @patch("companion.sp.run")
    def test_gate(self, run, ask, local):
        for a, v in [
            ("url", "file:///etc/passwd"),
            ("url", "https://x@y"),
            ("open", ".."),
            ("code", "/"),
            ("pbcopy", "a" * 65537),
            ("exec", "whoami"),
        ]:
            self.assertFalse(c.handle(dict(action=a, key="cc-demo", value=v)))
        ask.assert_not_called()
        for a, v in [
            ("url", "https://example.com"),
            ("pbcopy", "hello"),
            ("open", "."),
            ("code", "."),
            ("preview", "https://app.test"),
        ]:
            req = dict(action=a, key="cc-demo", value=v)
            ask.return_value = False
            self.assertFalse(c.handle(req))
            ask.return_value = True
            self.assertTrue(c.handle(req))
        self.assertEqual(run.call_count, 5)

    def test_changes(self):
        old = dict(
            freeGiB=10,
            cards=[
                dict(
                    project="app",
                    key="cc-demo",
                    branch="main",
                    agents=[],
                    pr=None,
                    preview=dict(state="Ready"),
                )
            ],
        )
        new = copy.deepcopy(old)
        new["cards"][0].update(event=[12, "ready"], pr=dict(checks="Failed"))
        self.assertEqual(len(list(c.events(old, new))), 2)
        self.assertEqual(list(c.events(new, new)), [])


if __name__ == "__main__":
    unittest.main()
