"""Private, single-purpose launcher. Nginx authenticates the Tailscale source."""

import json
import os
import secrets
import socketserver
import subprocess as sp
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

if __package__:
    from . import collect as board
else:
    import collect as board

folder = board.base / "board"
socket_path = folder / "launch.sock"
mux = ["tmux", "-L", "cloud-code"]
pending = {}
origin = (
    "https://dashboard." + (board.base / "domain").read_text().strip()
    if __name__ == "__main__"
    else ""
)


def validate(data):
    key = data["key"]
    if not isinstance(key, str) or not board.identity.fullmatch(key):
        raise ValueError
    snapshot = board.read(board.public / "state.json")
    if abs(time.time() - snapshot["time"]) > 120:
        raise ValueError
    card = next((c for c in snapshot["cards"] if c["key"] == key), None)
    root = board.work / key
    marker = board.base / (key + ".ready")
    if (
        not card
        or not root.is_dir()
        or root.is_symlink()
        or marker.is_symlink()
        or not marker.is_file()
        or not card.get("commit")
        or not card.get("branch")
        or card["branch"] != data["branch"]
        or card["commit"] != data["commit"]
        or board.run("git", "branch", "--show-current", cwd=root) != card["branch"]
        or board.run("git", "rev-parse", "--short", "HEAD", cwd=root) != card["commit"]
    ):
        raise ValueError
    return key


def pane_info(key):
    value = board.run(
        *mux,
        "list-panes",
        "-s",
        "-t",
        "=" + key,
        "-F",
        "#{pane_id} #{pane_pid} #{session_attached} #{pane_current_command}",
    )
    if not value:
        return None
    pane, pid, attached, command = value.split()
    return pane, pid, attached, command


def trust_prompt(key, info):
    pane, pid, clients, cmd = info
    if (
        clients != "0"
        or cmd != "claude"
        or (Path("/proc") / pid / "cwd").resolve() != board.work / key
    ):
        return False
    text = board.run(*mux, "capture-pane", "-p", "-t", pane) or ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return (
        len(lines) >= 8
        and lines[1:3] == ["Accessing workspace:", str(board.work / key)]
        and "Quick safety check:" in lines[3]
        and lines[-3:]
        == [
            "❯ No, exit",
            "Yes, I trust this folder",
            "enter to confirm · esc to cancel",
        ]
    )


def dispatch(data):
    key = validate(data)
    op = data["action"]
    info = pane_info(key)
    if op == "start" and not info:
        sp.run(
            [
                "systemd-run",
                "--user",
                "--scope",
                "--quiet",
                str(Path.home() / ".local/bin/cloud-session"),
                key,
                "mobile",
            ],
            check=True,
            timeout=12,
            stdout=sp.DEVNULL,
            stdin=sp.DEVNULL,
        )
        info = pane_info(key)
        if not info:
            raise ValueError
        pending[key] = (info[1], time.monotonic(), secrets.token_urlsafe(24))
    if not info:
        return {"state": "ended"}
    pane, pid, _, _ = info
    bridge = board.bridge_id(key, pid)
    if bridge:
        pending.pop(key, None)
        return {"state": "ready", "bridge": bridge}
    entry = pending.get(key)
    if entry and entry[0] == pid and trust_prompt(key, info):
        if time.monotonic() - entry[1] >= 300:
            pending[key] = entry = (pid, time.monotonic(), secrets.token_urlsafe(24))
        if op != "trust":
            return {"state": "trust", "challenge": entry[2]}
        if data.get("challenge") != entry[2]:
            raise ValueError
        pending.pop(key)
        sp.run([*mux, "send-keys", "-t", pane, "Down", "Enter"], check=True, timeout=3)
    elif op == "trust":
        raise ValueError
    return {"state": "waiting"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if (
            self.path != "/launch"
            or self.headers.get("Origin") != origin
            or self.headers.get("X-Workspace") != "launch"
            or self.headers.get("Content-Type") != "application/json"
            or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
        ):
            return self.send_error(403)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 2048:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if data["action"] not in ("start", "status", "trust"):
                raise ValueError
            body = json.dumps(dispatch(data)).encode()
        except (OSError, ValueError, KeyError, TypeError, sp.SubprocessError):
            return self.send_error(409)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    os.umask(0o077)
    socket_path.unlink(missing_ok=True)
    with socketserver.UnixStreamServer(str(socket_path), Handler) as server:
        sp.run(["setfacl", "-m", "u:www-data:rw", socket_path], check=True)
        server.serve_forever()
