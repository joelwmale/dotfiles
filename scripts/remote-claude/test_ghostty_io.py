import os
import pty
import subprocess
import sys
import termios
import unittest
from pathlib import Path
from unittest.mock import patch

from ghostty_io import PASTE, paste, translate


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
