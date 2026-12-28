"""Attach only to existing tmux sessions after a network interruption."""

import itertools
import shlex
import subprocess as sp
import sys
import time

from terminal_io import attach

MISSING = 42


def connect(ssh, name, agent, *, start=False, args=(), guard=lambda: True):
    for delay in itertools.chain((0, 1, 2, 4), itertools.repeat(8)):
        if delay:
            print(
                f"\r\033[KReconnecting in {delay}s · Ctrl-C to stop",
                end="",
                flush=True,
                file=sys.stderr,
            )
            time.sleep(delay)
            print("\r\033[K", end="", file=sys.stderr, flush=True)
        if not guard():
            raise RuntimeError("Checkout changed. Reopen from the original branch.")
        verb = "start" if start and not delay else "resume"
        # Never replay a prompt or create a second process on a retry.
        request = ["cloud-session", name, verb, agent]
        if verb == "start":
            request.extend(args)
        code = attach([*ssh, "-tt", shlex.join(request)], ssh)
        if code != 255:
            if delay and code == MISSING:
                raise RuntimeError("Session ended. Launch again when ready.")
            return code


def flush(name, validate):
    for delay in (0, 1, 3, 6):
        if delay:
            time.sleep(delay)
        validate()
        try:
            sp.run(
                ["mutagen", "sync", "flush", name],
                timeout=15,
                check=True,
                stdout=sp.DEVNULL,
                stderr=sp.PIPE,
            )
            validate()
            return
        except (sp.CalledProcessError, sp.TimeoutExpired):
            if delay == 6:
                raise RuntimeError(
                    f"Sync unavailable. Check claude-sync status for {name}."
                )
            print("Waiting for Mutagen to reconnect…", file=sys.stderr)
