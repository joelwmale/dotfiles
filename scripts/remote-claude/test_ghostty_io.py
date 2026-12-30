import os
import pty
import stat
import subprocess
import sys
import termios
import unittest
from pathlib import Path
from unittest.mock import patch

from ghostty_io import PASTE, ScrollCursor, paste, relay, translate


class Scrollback(unittest.TestCase):
    def test_scroll_redraw_and_return_at_every_split(self):
        c = ScrollCursor
        stream = c.SCROLL + b"history" + c.SHOW + c.LIVE + b"prompt"
        expected = c.HIDE + b"history" + c.HIDE + c.SHOW + b"prompt"
        for i in range(len(stream)):
            cursor = c()
            self.assertEqual(
                cursor.feed(stream[:i]) + cursor.feed(stream[i:]), expected
            )

    def test_preserves_app_hidden_cursor_and_other_titles(self):
        c = ScrollCursor()
        title = b"\x1b]0;project\x07"
        self.assertEqual(
            c.feed(c.HIDE + c.SCROLL + title + c.LIVE), c.HIDE * 2 + title + c.HIDE
        )
        self.assertEqual(c.feed(c.SHOW), c.SHOW)


class Clipboard(unittest.TestCase):
    def test_shortcut_split_across_reads(self):
        for i in range(1, len(PASTE)):
            first, pending = translate(b"ab" + PASTE[:i], lambda: b"unexpected")
            second, pending = translate(
                pending + PASTE[i:] + b"\x1b[A", lambda: b"image"
            )
            self.assertEqual((first + second, pending), (b"abimage\x1b[A", b""))

    @patch("ghostty_io.action", return_value=True)
    @patch("ghostty_io.sp.check_output", return_value=b"")
    def test_text_paste_stays_native(self, output, action):
        self.assertEqual(paste(["ssh", "host"], "device"), b"")
        self.assertEqual(output.call_count, 1)
        action.assert_called_once_with("device", "paste_from_clipboard")

    @patch("ghostty_io.sp.check_output")
    def test_image_is_bracketed_without_enter(self, output):
        png = b"\x89PNG\r\n\x1a\nexample"
        path = b"/home/test/.cache/cloud-claude-images/tmp123.png"
        output.side_effect = [png, path + b"\n"]
        self.assertEqual(
            paste(["ssh", "host"], "device"), b"\x1b[200~" + path + b"\x1b[201~"
        )
        self.assertEqual(output.call_args.kwargs["input"], png)

    def test_private_socket_lifetime(self):
        ssh = ["ssh", "-o", "StrictHostKeyChecking=yes", "user@host"]
        command = [*ssh, "-tt", "cloud-session example attach"]
        sockets = []

        def verify(main, upload, device):
            socket = Path(main[2])
            self.assertEqual(main[1], "-S")
            self.assertEqual(upload[1:3], main[1:3])
            self.assertEqual(stat.S_IMODE(socket.parent.stat().st_mode), 0o700)
            self.assertIn("ControlMaster=yes", main)
            self.assertIn("ControlPersist=no", main)
            self.assertIn("ControlMaster=no", upload)
            self.assertEqual(main[-len(command) + 1 :], command[1:])
            self.assertEqual(upload[-len(ssh) + 1 :], ssh[1:])
            sockets.append(socket)
            socket.touch()
            return 255

        with patch("ghostty_io.run_terminal", side_effect=verify):
            for _ in range(2):
                self.assertEqual(relay(command, ssh, "device"), 255)
                self.assertFalse(sockets[-1].parent.exists())
        self.assertNotEqual(*sockets)

    def test_relay_disconnect(self):
        master, slave = pty.openpty()
        try:
            before = termios.tcgetattr(slave)
            code = """from unittest.mock import patch
from terminal_io import attach
with patch("ghostty_io.action",return_value=True) as action:
    status=attach(["/bin/sh","-c","exit 255"],["ssh","host"])
    assert action.call_args.args[1]=="deactivate_key_table"
    raise SystemExit(status)
"""
            result = subprocess.run(
                [sys.executable, "-B", "-c", code],
                cwd=Path(__file__).parent,
                stdin=slave,
                stdout=slave,
                timeout=5,
            )
            self.assertEqual(result.returncode, 255)
            self.assertEqual(termios.tcgetattr(slave), before)
            os.set_blocking(master, False)
            self.assertIn(b"\x1b[?1006l", os.read(master, 4096))
        finally:
            os.close(master)
            os.close(slave)


if __name__ == "__main__":
    unittest.main()
