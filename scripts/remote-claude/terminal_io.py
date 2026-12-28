"""Restore the local terminal even when SSH loses its connection mid-session."""

import os
import subprocess
import sys
import termios


def attach(command):
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd) if os.isatty(fd) else None
    try:
        return subprocess.call(command)
    finally:
        if saved is not None and os.isatty(sys.stdout.fileno()):
            # A disconnected tmux cannot send its normal terminal teardown.
            modes = (1000, 1001, 1002, 1003, 1004, 1005, 1006, 1015, 1016, 2004, 1049)
            cleanup = "".join(f"\033[?{mode}l" for mode in modes)
            try:
                os.write(sys.stdout.fileno(), (cleanup + "\033[0m\033[?25h").encode())
            finally:
                termios.tcsetattr(fd, termios.TCSANOW, saved)
                termios.tcflush(fd, termios.TCIFLUSH)
