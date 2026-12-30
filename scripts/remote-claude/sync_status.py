#!/usr/bin/env python3
"""Project, links and sync state for Claude's status line.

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
CODE = Path.home() / "Code"
FIRST_READ = 16_000_000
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


def changed_into(command):
    """Folders a shell command enters, following names set earlier in the same command."""
    names = dict(HOME=str(Path.home()))

    def full(path):
        path = re.sub(r"^~(?=/|$)", names["HOME"], path)
        return re.sub(r"\$\{?(\w+)\}?", lambda m: names.get(m[1], m[0]), path)

    steps = r"""(?:^|[;&|(\n])\s*(?:export\s+)?(?:(\w+)=|cd\s+)["']?([^\s;&|"')]+)"""
    for name, path in re.findall(steps, command):
        if name:
            names[name] = full(path)
        else:
            yield full(path)


def moved_to(row):
    """Paths an agent edited or changed into, oldest first. Reading a file is not moving."""
    content = (row.get("message") or {}).get("content")
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict) or block.get("type") != "tool_use":
            continue
        asked = block.get("input") or {}
        if block.get("name") in ("Edit", "Write", "NotebookEdit"):
            yield str(asked.get("file_path") or asked.get("notebook_path") or "")
        elif block.get("name") == "Bash":
            yield from changed_into(str(asked.get("command", "")))


def follow(base, asked, find):
    """The project the agent last worked in, else the one Claude was opened in."""
    workspace = asked.get("workspace") or {}
    opened = find(workspace.get("project_dir") or asked.get("cwd") or "")
    session = str(asked.get("session_id", ""))
    if not re.fullmatch(r"[0-9a-f-]{36}", session):
        return opened
    memo = base / "following" / session
    seen = load(memo)
    try:
        with open(asked.get("transcript_path") or "", "rb") as log:
            size = log.seek(0, os.SEEK_END)
            start = seen.get("read", 0)
            if start > size:
                start, seen = 0, {}
            if not seen:
                start = max(0, size - FIRST_READ)
            log.seek(start)
            fresh = log.read(size - start)
    except OSError:
        return opened
    fresh = fresh[: fresh.rfind(b"\n") + 1]
    path = seen.get("path", "")
    for line in fresh.splitlines():
        if b'"tool_use"' not in line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        path = next((p for p in reversed(list(moved_to(row))) if find(p)), path)
    if fresh or not seen:
        memo.parent.mkdir(exist_ok=True)
        if not seen:
            for old in memo.parent.iterdir():
                if time.time() - old.stat().st_mtime > 30 * 86400:
                    old.unlink(missing_ok=True)
        temporary = memo.with_name(f"{session}.{os.getpid()}")
        temporary.write_text(json.dumps(dict(read=start + len(fresh), path=path)))
        temporary.replace(memo)
    return find(path) or opened


def project(card, name):
    """The name people use for a workspace, which its folder name often hides."""
    return card.get("project") or name[3:-13] or name


def find_card(board, name):
    return next((c for c in board.get("cards", []) if c["key"] == name), {})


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
        parts.append(link("Preview" + ("" if ready else " not loading"), url,
                          CYAN if ready else RED))
    elif state == "Building":
        parts.append(DIM + "Preview building" + RESET)
    elif state == "Build failed":
        parts.append(RED + "Preview failed" + RESET)
    pr, repo = card.get("pr") or {}, card.get("repo", "")
    if isinstance(pr.get("number"), int) and re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        checks = pr.get("checks", "")
        colour = {"Failed": RED, "Pending": YELLOW}.get(checks, CYAN)
        label = f"PR #{pr['number']}" + (f" {checks.lower()}" if checks else "")
        parts.append(link(label, f"https://github.com/{repo}/pull/{pr['number']}", colour))
    return parts


def mac_folder(base):
    roots = {}
    for active in base.glob("cc-*/active"):
        if text(active):
            roots[text(active)] = active.parent.name

    def find(path):
        inside = [r for r in roots if path == r or path.startswith(r + "/")]
        if inside:
            return roots[max(inside, key=len)]
        # Projects that do not sync still count as where the agent is working.
        folder = Path(path)
        for root in (folder, *folder.parents):
            if CODE in root.parents and (root / ".git").exists():
                return str(root)
        return ""

    return find


def server_folder(base):
    def find(path):
        match = re.match(re.escape(str(base / "work")) + r"/(cc-[a-z0-9-]+)(/|$)", path)
        return match[1] if match else ""

    return find


def on_mac(base, asked, now):
    """Project name, its folder, and what to say about it."""
    name = follow(base, asked, mac_folder(base))
    if not name.startswith("cc-"):
        return Path(name).name, name, []
    board = load(base / "board.json")
    card = find_card(board, name)
    wrong = problem(base, name)
    if wrong:
        sync = f"{RED}Mac not in sync: {wrong}{RESET}"
    elif now - board.get("time", 0) > STALE:
        sync = f"{YELLOW}Mac can't reach server, check Tailscale{RESET}"
    else:
        sync = f"{GREEN}Mac synced{RESET}"
    parts = [*links(card), sync]
    held = len(load(base / name / "blocked.json"))
    if held:
        parts.append(f"{DIM}{held} held back{RESET}")
    if any(a["state"] in ("Working", "Approval") for a in card.get("agents", [])):
        parts.append(f"{RED}Claude also on server{RESET}")
    return project(card, name), text(base / name / "active"), parts


def on_server(base, asked, now):
    name = follow(base, asked, server_folder(base))
    if not name:
        return "", "", []
    mac = load(base / "mac.json")
    wrong = mac.get("problems", {}).get(name)
    quiet = now - mac.get("time", 0)
    if wrong:
        sync = f"{RED}Server not in sync: {wrong}{RESET}"
    elif quiet > STALE:
        sync = f"{DIM}Server, Mac offline {age(quiet)}{RESET}"
    else:
        sync = f"{GREEN}Server synced{RESET}"
    board = load(base / "board/public/state.json")
    card = find_card(board, name)
    return project(card, name), str(base / "work" / name), [*links(card), sync]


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
    if (server / "work").is_dir():
        name, root, parts = on_server(server, asked, time.time())
    else:
        base = Path.home() / "Library/Application Support/remote-claude"
        name, root, parts = on_mac(base, asked, time.time())
    # statusline.sh puts the first line at the top, with the branch it finds there.
    if name:
        print(f"{name}\t{root}")
        print(f"{DIM} | {RESET}".join(parts))


if __name__ == "__main__":
    os.umask(0o077)
    main()
