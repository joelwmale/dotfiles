"""Decide which computer has the latest conversation, and move it when asked."""

import json
import os
import re
import subprocess as sp
import tempfile
import time
from datetime import datetime
from pathlib import Path

import chats
from bridge import HERE, save, unsafe
from history_copy import PRIVATE
from history_return import quote

LIMIT = 400_000
KEPT = "[Kept on the Mac: this line looked private]"


def compare(mac, server):
    """Return (side, chat, other) where side is mac, server, both, same or new."""
    newest = server[0] if server else None
    if not mac:
        return ("server", newest, None) if newest else ("new", None, None)
    twin = max(
        (c for c in server if c["common"]), key=lambda c: c["turn"], default=None
    )
    if newest and newest is not twin and newest["turn"] > mac["turn"]:
        return "server", newest, mac
    if not twin:
        return "mac", mac, None
    if mac["after"] and twin["after"]:
        return "both", mac, twin
    if mac["after"]:
        return "mac", mac, twin
    return ("server" if twin["after"] else "same"), twin, mac


def look(roots, names, ssh, own=None):
    """Compare the newest Mac conversation in `roots` with those in `names`."""
    local = [c for r in roots for c in chats.newest(r)]
    mac = max(local, key=lambda c: c["turn"], default=None)
    known = chats.read(mac["path"])[1] if mac else []
    found = sp.run(
        [*ssh, "python3 -I -c " + quote((HERE / "chats.py").read_text())],
        input=json.dumps(dict(names=names, known=known)).encode(),
        stdout=sp.PIPE,
        timeout=60,
    )
    if found.returncode:
        raise RuntimeError("Could not read conversations from the server")
    server = [
        c
        for c in json.loads(found.stdout)
        if own in (None, c["workspace"]) or c["common"]
    ]
    twin = next((c for c in server if c["common"]), None)
    if twin:
        mac = chats.read(mac["path"], theirs(mac["path"], twin["common"]))[0]
    return compare(mac, server)


def theirs(path, common):
    """Row ids up to and including the last one both computers have."""
    ids = chats.read(path)[1]
    return frozenset(ids[: ids.index(common) + 1])


def describe(chat):
    when = datetime.fromisoformat(chat["turn"].replace("Z", "+00:00")).timestamp()
    ago = max(0, int(time.time() - when)) // 60
    age = f"{ago} min" if ago < 60 else f"{ago // 60}h" if ago < 2880 else f"{ago // 1440}d"
    return f"“{' '.join(chat['last'].split())[:60]}” ({age} ago)"


def open_here(chat):
    """True while a Claude on this Mac still has this conversation open."""
    for f in (Path.home() / ".claude/sessions").glob("*.json"):
        try:
            live = json.loads(f.read_text())
            if live.get("sessionId") == chat["id"]:
                os.kill(int(live["pid"]), 0)
                return True
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return False


def clean(text, folders):
    if "-----BEGIN " in text or "\0" in text:
        return KEPT
    # Paths are rewritten first, as long ones would otherwise look like keys.
    for name, path in sorted(folders.items(), key=lambda x: -len(x[1])):
        text = re.sub(
            re.escape(path) + r"(?![\w.-])", "~/.local/share/cloud-code/work/" + name, text
        )
    return "\n".join(KEPT if PRIVATE.search(x) else x for x in text.splitlines())


def turns(path, folders, after=None):
    """Text of a Mac conversation, or of the part after row `after`."""
    skipping, found = after is not None, []
    for row in chats.rows(path):
        if skipping:
            skipping = row.get("uuid") != after
            continue
        summary = row.get("isCompactSummary") and not row.get("isSidechain")
        text = chats.spoken({**row, "isCompactSummary": False} if summary else row)
        if text is None:
            continue
        if summary and after is None:
            # A summary already covers everything before it.
            found = []
        elif summary:
            continue
        body = re.sub(
            r"<system-reminder>.*?</system-reminder>", "", text, flags=re.S
        ).strip()
        if body:
            found.append([row["uuid"], row["type"], row["timestamp"], clean(body, folders)])
    while found and sum(len(t[3]) for t in found) > LIMIT:
        found.pop(0)
    with tempfile.TemporaryDirectory() as tmp:
        scan = Path(tmp).resolve() / "scan"
        scan.mkdir()
        for i, turn in enumerate(found):
            (scan / f"{i}.txt").write_text(turn[3])
        blocked = unsafe(scan)
    for i, turn in enumerate(found):
        if f"{i}.txt" in blocked:
            turn[3] = KEPT
    return found


def send(mac, twin, name, folders, ssh):
    """Add the Mac's turns to the server conversation. Returns its id."""
    found = turns(mac["path"], folders, mac["common"] and twin and twin["common"])
    if not found:
        raise RuntimeError("Nothing in the Mac conversation can be sent.")
    hidden = sum(KEPT in t[3] for t in found)
    if hidden:
        print(f"{hidden} messages held lines that looked private. Those lines stayed here.")
    payload = dict(turns=found)
    if twin:
        payload.update(workspace=twin["workspace"], id=twin["id"])
    result = sp.run(
        [*ssh, "cloud-history", name],
        input=json.dumps(payload).encode(),
        stdout=sp.PIPE,
        timeout=120,
    )
    if result.returncode:
        raise RuntimeError("The server did not accept the conversation.")
    return result.stdout.decode().strip()


def settled(state, roots):
    """True if the newest Mac conversation was already dealt with."""
    files = [f for r in roots for f in chats.folder(r).glob("*.jsonl")]
    if not files:
        return True
    last = max(files, key=lambda f: f.stat().st_mtime)
    marker = state / "handover.json"
    return marker.exists() and json.loads(marker.read_text()) == [
        last.stem,
        last.stat().st_size,
    ]


def settle(state, roots):
    files = [f for r in roots for f in chats.folder(r).glob("*.jsonl")]
    if files:
        last = max(files, key=lambda f: f.stat().st_mtime)
        save(state / "handover.json", [last.stem, last.stat().st_size])


def ask(question, default=True):
    try:
        answer = input(f"{question} [{'Y/n' if default else 'y/N'}] ").strip().lower()
    except EOFError:
        return False
    return answer.startswith("y") if answer else default


def note(folders, trees):
    lines = [
        "This conversation was moved from the server to this Mac. Chrome, macOS apps and",
        "Mac paths are available here. The cloud-* commands and server databases are not.",
        "Files and commits sync with the server by themselves. Folders that sync stay on",
        "their branch, so never run git switch or git checkout BRANCH in them. Work in the",
        "folder that already has the branch:",
    ]
    for name, path in folders.items():
        if name in trees:
            lines.append(f"- {trees[name]}: {path}")
    return "\n".join(lines)
