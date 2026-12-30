"""Restore the local terminal even when SSH loses its connection mid-session."""

import os
import subprocess
import sys
import termios


def attach(command, ssh=None):
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd) if os.isatty(fd) else None
    try:
        if ssh and saved is not None and os.isatty(1):
            from ghostty_io import action, relay

            device = os.ttyname(fd)
            if action(device, "activate_key_table:cloudclaude"):
                try:
                    return relay(command, ssh, device)
                finally:
                    action(device, "deactivate_key_table")
            if os.environ.get("TERM_PROGRAM", "").lower() == "ghostty":
                print(
                    "Ghostty shortcuts unavailable. Use Shift-drag and Command-C for native copy.",
                    file=sys.stderr,
                )
        return subprocess.call(command)
    finally:
        if saved is not None and os.isatty(sys.stdout.fileno()):
            # A disconnected tmux cannot send its normal terminal teardown.
            modes = (1000, 1001, 1002, 1003, 1004, 1005, 1006, 1015, 1016, 2004)
            cleanup = "".join(f"\033[?{mode}l" for mode in modes)
            # 1049l restores the saved cursor even outside full screen, so save it first.
            cleanup += "\0337\033[?1049l"
            try:
                os.write(sys.stdout.fileno(), (cleanup + "\033[0m\033[?25h").encode())
            finally:
                termios.tcsetattr(fd, termios.TCSANOW, saved)
                termios.tcflush(fd, termios.TCIFLUSH)
