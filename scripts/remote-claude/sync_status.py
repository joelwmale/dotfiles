#!/usr/bin/env python3
"""Second status line for Claude: where it runs, whether both sides match, and links.

Runs on the Mac and, installed as cloud-status, on the server. Reads local files only,
so it stays fast and keeps working offline.
"""

import json
import os
import re
import sys
import time
from pathlib import Path

DIM, RED, YELLOW, GREEN, CYAN, RESET = (
    f"\033[{n}m" for n in ("2", "31", "33", "32", "36", "0")
)
STALE = 180
PLAIN = (
    ("Waiting for matching", ""),
    ("matching source files", ""),
    ("History diverged", "both sides have different commits"),
    ("Checkout moved", "this folder is on another branch"),
    ("Project moved", "this folder is on another branch"),
    ("Staged changes", "commits are waiting on staged changes"),
    ("may hold a password", "a commit may hold a password, so it stayed here"),
    ("kept off the server", "a commit holds a file that never leaves the Mac"),
    ("Both sides changed", "the same file changed on both sides"),
    ("Mutagen paused", "file sync is paused or has a conflict"),
    ("changed origin", "the GitHub address changed"),
)


def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def text(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def problem(base, name):
    """What stops this workspace syncing, in plain words. Empty when all is well."""
    found = [text(base / name / "error")]
    for line in text(base / "git-error").splitlines():
        key, _, message = line.partition(" ")
        if key == name:
            found.append(message)
    for message in filter(None, found):
        for known, plain in PLAIN:
            if known in message:
                if plain:
                    return plain
                break
        else:
            return message.splitlines()[0][:70]
    return ""


def report(base):
    """Sent to the server each minute, so its status line can say the same."""
    names = [p.parent.name for p in base.glob("cc-*/active")]
    found = {n: problem(base, n) for n in names}
    return dict(time=int(time.time()), problems={n: p for n, p in found.items() if p})


def age(seconds):
    minutes = int(seconds) // 60
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60}h" if minutes < 2880 else f"{minutes // 1440}d"


def link(label, url, colour=CYAN):
    return f"\033]8;;{url}\033\\{colour}{label}{RESET}\033]8;;\033\\"


def links(card):
    parts = []
    preview = card.get("preview") or {}
    url, state = preview.get("url", ""), preview.get("state")
    if re.fullmatch(r"https://[a-z0-9.-]+", url):
        ready = state == "Ready"
        parts.append(link("Preview" if ready else "Preview not loading", url,
                          CYAN if ready else RED))
    elif state == "Building":
        parts.append(DIM + "Preview building" + RESET)
    elif state == "Build failed":
        parts.append(RED + "Preview failed" + RESET)
    pr, repo = card.get("pr") or {}, card.get("repo", "")
    if isinstance(pr.get("number"), int) and re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        checks = pr.get("checks", "")
        colour = {"Failed": RED, "Pending": YELLOW}.get(checks, CYAN)
        label = f"PR #{pr['number']}" + (f" checks {checks.lower()}" if checks else "")
        parts.append(link(label, f"https://github.com/{repo}/pull/{pr['number']}", colour))
    if card.get("pending"):
        parts.append(f"{YELLOW}{card['pending']} not pushed{RESET}")
    return parts


def on_mac(base, cwd, now):
    for active in base.glob("cc-*/active"):
        root = text(active)
        if root and (cwd == root or cwd.startswith(root + "/")):
            break
    else:
        return []
    name = active.parent.name
    board = load(base / "board.json")
    wrong = problem(base, name)
    if wrong:
        sync = f"{RED}not in sync: {wrong}{RESET}"
    elif now - board.get("time", 0) > STALE:
        sync = f"{YELLOW}server unreachable, check Tailscale or wifi{RESET}"
    else:
        sync = f"{GREEN}in sync with server{RESET}"
    parts = [f"{CYAN}Mac{RESET}", sync]
    held = len(load(base / name / "blocked.json"))
    if held:
        parts.append(f"{YELLOW}{held} file{'s' * (held > 1)} held back{RESET}")
    card = next((c for c in board.get("cards", []) if c["key"] == name), {})
    if any(a["state"] in ("Working", "Approval") for a in card.get("agents", [])):
        parts.append(f"{RED}Claude is also working on the server{RESET}")
    return parts + links(card)


def on_server(base, cwd, now):
    match = re.match(re.escape(str(base / "work")) + r"/(cc-[a-z0-9-]+)(/|$)", cwd)
    if not match:
        return []
    name, mac = match[1], load(base / "mac.json")
    wrong = mac.get("problems", {}).get(name)
    quiet = now - mac.get("time", 0)
    if wrong:
        sync = f"{RED}not in sync: {wrong}{RESET}"
    elif quiet > STALE:
        sync = f"{DIM}Mac offline {age(quiet)}, will catch up{RESET}"
    else:
        sync = f"{GREEN}in sync with Mac{RESET}"
    board = load(base / "board/public/state.json")
    card = next((c for c in board.get("cards", []) if c["key"] == name), {})
    return [f"{CYAN}Server{RESET}", sync, *links(card)]


def main():
    server = Path.home() / ".local/share/cloud-code"
    if sys.argv[1:] == ["--mac"]:
        data = json.load(sys.stdin)
        temporary = server / "mac.new"
        temporary.write_text(
            json.dumps(dict(time=int(data["time"]), problems=dict(data["problems"])))
        )
        temporary.replace(server / "mac.json")
        return
    asked = json.load(sys.stdin)
    cwd = (asked.get("workspace") or {}).get("project_dir") or asked.get("cwd") or ""
    if (server / "work").is_dir():
        parts = on_server(server, cwd, time.time())
    else:
        base = Path.home() / "Library/Application Support/remote-claude"
        parts = on_mac(base, cwd, time.time())
    sys.stdout.write(f"{DIM} | {RESET}".join(parts))


if __name__ == "__main__":
    os.umask(0o077)
    main()
