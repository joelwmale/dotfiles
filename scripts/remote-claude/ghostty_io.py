"""Ghostty-only key table and SSH relay for explicit clipboard pastes."""

import errno
import os
import pty
import re
import select
import signal
import subprocess as sp
import sys
import tempfile
import termios
import tty
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASTE = b"\x1b[9972~"


def action(device, name):
    if (
        sys.platform != "darwin"
        or os.environ.get("TERM_PROGRAM", "").lower() != "ghostty"
    ):
        return False
    try:
        return (
            sp.check_output(
                ["osascript", HERE / "ghostty.applescript", device, name],
                timeout=3,
                stderr=sp.DEVNULL,
                stdin=sp.DEVNULL,
            ).strip()
            == b"true"
        )
    except (OSError, sp.SubprocessError):
        return False


def paste(ssh, device):
    try:
        data = sp.check_output(
            ["osascript", "-l", "JavaScript", HERE / "clipboard.js"],
            stdin=sp.DEVNULL,
            stderr=sp.DEVNULL,
            timeout=10,
        )
        if not data:
            if not action(device, "paste_from_clipboard"):
                raise ValueError("Text paste unavailable")
            return b""
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Image data unavailable")
        path = sp.check_output(
            [*ssh, "cloud-image"], input=data, timeout=35, stderr=sp.DEVNULL
        ).strip()
        if not re.fullmatch(
            rb"/home/[\w.-]+/\.cache/cloud-claude-images/tmp[\w-]+\.png", path
        ):
            raise ValueError("Invalid upload response")
        return b"\x1b[200~" + path + b"\x1b[201~"
    except (OSError, sp.SubprocessError, ValueError):
        sp.run(
            [
                "osascript",
                "-e",
                'display notification "Check the SSH connection and 16 MiB PNG limit." with title "Claude paste failed"',
            ],
            stdin=sp.DEVNULL,
            stdout=sp.DEVNULL,
            stderr=sp.DEVNULL,
        )
        return b""


SWITCH = b"\x1b[9973~"


def switch():
    sp.Popen(
        [sys.executable, HERE / "companion.py", "pick"],
        stdin=sp.DEVNULL,
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
        start_new_session=True,
    )


def translate(data, callback):
    result = bytearray()
    while PASTE in data or SWITCH in data:
        if SWITCH in data and (
            PASTE not in data or data.index(SWITCH) < data.index(PASTE)
        ):
            chunk, _, data = data.partition(SWITCH)
            result.extend(chunk)
            switch()
            continue
        chunk, _, data = data.partition(PASTE)
        result.extend(chunk)
        result.extend(callback())
    for i in range(min(len(data), len(PASTE) - 1), 0, -1):
        if data.endswith((PASTE[:i], SWITCH[:i])):
            return bytes(result) + data[:-i], data[-i:]
    return bytes(result) + data, b""


class ScrollCursor:
    """Consume tmux state titles and suppress cursor redraws in scrollback."""

    SCROLL = b"\x1b]0;Cloud Code (scrollback)\x07"
    LIVE = b"\x1b]0;Cloud Code (live)\x07"
    SHOW = b"\x1b[?25h"
    HIDE = b"\x1b[?25l"
    tokens = (SCROLL, LIVE, SHOW, HIDE)
    pattern = re.compile(b"|".join(map(re.escape, tokens)))

    def __init__(self):
        self.scrolling = False
        self.visible = True
        self.pending = b""

    def replace(self, match):
        token = match[0]
        if token in (self.SCROLL, self.LIVE):
            self.scrolling = token == self.SCROLL
        else:
            self.visible = token == self.SHOW
        return self.HIDE if self.scrolling or not self.visible else self.SHOW

    def feed(self, data):
        data = self.pending + data
        self.pending = b""
        # PTY reads can split an escape sequence anywhere.
        start = data.rfind(b"\x1b", -len(self.SCROLL))
        if start >= 0:
            tail = data[start:]
            if any(len(tail) < len(t) and t.startswith(tail) for t in self.tokens):
                self.pending = tail
                data = data[:start]
        return self.pattern.sub(self.replace, data)


def write(fd, data):
    while data:
        data = data[os.write(fd, data) :]


def relay(command, ssh, device):
    # One private control socket per terminal. Keep other SSH clients independent.
    if command[0] != "ssh" or command[: len(ssh)] != ssh:
        return run_terminal(command, ssh, device)
    with tempfile.TemporaryDirectory(prefix="cc-", dir="/tmp") as folder:
        socket = os.path.join(folder, "ssh")
        main = [
            "ssh",
            "-S",
            socket,
            "-o",
            "ControlMaster=yes",
            "-o",
            "ControlPersist=no",
            *command[1:],
        ]
        # OpenSSH falls back to a fresh authenticated connection if the socket is missing.
        upload = ["ssh", "-S", socket, "-o", "ControlMaster=no", *ssh[1:]]
        return run_terminal(main, upload, device)


def run_terminal(command, ssh, device):
    cursor = ScrollCursor()
    size = termios.tcgetwinsize(0)
    pid, master = pty.fork()
    if not pid:
        try:
            termios.tcsetwinsize(0, size)
            os.execvp(command[0], command)
        finally:
            os._exit(127)

    def resize(*_):
        termios.tcsetwinsize(master, termios.tcgetwinsize(0))

    previous = signal.signal(signal.SIGWINCH, resize)
    pending = b""
    try:
        tty.setraw(0, termios.TCSANOW)
        while True:
            readable, _, _ = select.select(
                [master, 0], [], [], 0.04 if pending else None
            )
            if master in readable:
                data = os.read(master, 65536)
                if not data:
                    break
                write(1, cursor.feed(data))
            if 0 in readable:
                data = os.read(0, 65536)
                if not data:
                    break
                mapped, pending = translate(pending + data, lambda: paste(ssh, device))
                write(master, mapped)
            elif not readable:
                write(master, pending)
                pending = b""
    except OSError as exc:
        if exc.errno != errno.EIO:
            raise
    finally:
        signal.signal(signal.SIGWINCH, previous)
        os.close(master)
        _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status)
