"""Copy a server conversation back to the Mac so it can continue there."""

import gzip
import json
import os
import re
import subprocess as sp
import sys
import tempfile
import time
import uuid
from pathlib import Path

from history_copy import key

WORK = re.compile(r"/home/[^/\"\s]+/\.local/share/cloud-code/work/(cc-[a-z0-9-]{1,64})")
# Everything else ties a transcript to the live server process or its API requests.
KEEP = {"user", "assistant", "system", "attachment", "summary"}

LIST = r"""
import json, sys
from pathlib import Path
out = []
for name in json.load(sys.stdin):
    folder = Path.home() / ".claude/projects"
    for f in folder.glob("*-cloud-code-work-" + name + "/*.jsonl"):
        first = last = None
        for line in f.open(errors="replace"):
            if '"type":"user"' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            text = (row.get("message") or {}).get("content")
            if isinstance(text, list):
                text = " ".join(b.get("text", "") for b in text if b.get("type") == "text")
            if row.get("type") == "user" and not row.get("isMeta") and text and text[0] != "<":
                first, last = first or text, text
        if first:
            out.append(dict(id=f.stem, path=str(f), at=f.stat().st_mtime, first=first[:200], last=last[:200]))
print(json.dumps(sorted(out, key=lambda x: -x["at"])))
"""


def convert(lines, session, root, folders):
    """Yield rows for the Mac: new session id, Mac paths, conversation only."""

    def local(match):
        return folders.get(match[1], match[0])

    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue  # The server may still be writing the last line.
        if row.get("type") not in KEEP:
            continue
        row = json.loads(WORK.sub(local, json.dumps(row, ensure_ascii=False)))
        row["sessionId"] = session
        if "cwd" in row:
            row["cwd"] = str(root)
        yield json.dumps(row, ensure_ascii=False)


def fetch(ssh, names):
    script = f"python3 -I -c {quote(LIST)}"
    found = sp.run(
        [*ssh, script], input=json.dumps(names).encode(), stdout=sp.PIPE, timeout=60
    )
    if found.returncode:
        raise RuntimeError("Could not read conversations from the server")
    return json.loads(found.stdout)


def quote(text):
    return "'" + text.replace("'", "'\\''") + "'"


def describe(chat):
    when = time.strftime("%a %d %b %H:%M", time.localtime(chat["at"]))
    return f"{chat['id'][:8]}  {when}  {' '.join(chat['last'].split())[:70]}"


def bring(root, names, folders, ssh, args):
    chats = fetch(ssh, names)
    if not chats:
        raise RuntimeError("No server conversations for this project.")
    if args[:1] == ["--list"]:
        print("\n".join(map(describe, chats)))
        return
    if args and re.fullmatch("[0-9a-f]{4,8}[0-9a-f-]*", args[0]):
        wanted, *args = args
        chats = [c for c in chats if c["id"].startswith(wanted)]
        if len(chats) != 1:
            raise RuntimeError("No single match. See claude-here --list")
    copy_here(chats[0], root, folders, ssh, args)


def copy_here(chat, root, folders, ssh, args):
    raw = sp.run(
        [*ssh, "gzip -c " + quote(chat["path"])],
        stdout=sp.PIPE,
        check=True,
        timeout=120,
    ).stdout
    session = str(uuid.uuid4())
    folder = Path.home() / ".claude/projects" / key(root)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    lines = gzip.decompress(raw).decode(errors="replace").splitlines()
    with tempfile.NamedTemporaryFile("w", dir=folder, delete=False) as out:
        for row in convert(lines, session, root, folders):
            out.write(row + "\n")
    os.replace(out.name, folder / (session + ".jsonl"))
    print("Continuing on this Mac. The server keeps its copy.", flush=True)
    os.chdir(root)
    if os.environ.get("CLAUDE_HERE_PRINT"):
        print(session)
        return
    os.execvp("claude", ["claude", "--resume", session, "--chrome", *args])


def workspaces(base, root, name):
    """This folder's workspace first, then the project it was started from."""
    names = [name]
    marker = base / name / "linked.json"
    if marker.is_file():
        names.append(json.loads(marker.read_text())["parent"])
    folders = {
        f.parent.name: f.read_text().strip() for f in base.glob("cc-*/active")
    }
    return names, {**folders, name: str(root)}


if __name__ == "__main__":
    sys.exit("Use claude-here")
