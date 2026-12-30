import os
import pty
import subprocess
import sys
import termios
import unittest
from pathlib import Path


class Terminal(unittest.TestCase):
    def test_disconnect(self):
        master, slave = pty.openpty()
        try:
            before = termios.tcgetattr(slave)
            program = """import sys
from terminal_io import attach
sys.exit(attach([sys.executable, '-c', "import os,tty; tty.setraw(0); os.write(1,bytes([27])+b'[?1006h'); raise SystemExit(255)"]))
"""
            result = subprocess.run(
                [sys.executable, "-B", "-c", program],
                cwd=Path(__file__).parent,
                stdin=slave,
                stdout=slave,
                timeout=5,
            )
            self.assertEqual(result.returncode, 255)
            self.assertEqual(termios.tcgetattr(slave), before)
            os.set_blocking(master, False)
            data = os.read(master, 4096)
            self.assertIn(b"\033[?1006h", data)
            for mode in (1000, 1002, 1003, 1006, 1049):
                self.assertIn(f"\033[?{mode}l".encode(), data)
            # Without the save, leaving a screen never entered moves the cursor.
            self.assertIn(b"\0337\033[?1049l", data)
            self.assertTrue(data.endswith(b"\033[?25h"))
        finally:
            os.close(slave)
            os.close(master)


if __name__ == "__main__":
    unittest.main()
