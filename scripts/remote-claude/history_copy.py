#!/usr/bin/env python3
"""One-way, text-only Claude history import. Never put ~/.claude under Mutagen."""

import json
import os
import re
import subprocess as sp
import sys
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

PRIVATE = re.compile(
    r'(?i)-----BEGIN |(?:password|passwd|private[_ -]?key|secret|token|api[_ -]?key|authorization|cookie|database_url|db_[a-z]+)["\x27\s]*[:=]\s*\S+'
    r"|://[^/\s]+:[^/\s]+@|(?:sk|rk|pk)_live_|bearer\s+\S+|[?&](?:code|sig|key|signature|auth|access_token)="
    r"|(?:select\b.{0,300}\bfrom|insert\s+into|copy\s+\w+\s+from|create\s+table|mysqldump|pg_dump|sqlite format 3)"
    r"|<[/]?(?:system-reminder|local-command|command-name|task-notification|tool_result|teammate-message)"
    r"|[A-Za-z0-9+/=_-]{100,}"
)


def key(root):
    return re.sub("[^a-zA-Z0-9]", "-", str(root))


def parts(x, root):
    role = x.get("type")
    if (
        role not in ("user", "assistant")
        or x.get("isSidechain")
        or x.get("isMeta")
        or x.get("isCompactSummary")
    ):
        return
    if (
        not Path(x.get("cwd") or ".").is_relative_to(root)
        or ".." in Path(x.get("cwd") or ".").parts
    ):
        return
    if role == "user" and x.get("promptSource") not in (
        None,
        "typed",
        "queued",
        "sdk",
        "remote",
    ):
        return
    m = x.get("message") or {}
    if m.get("role") != role:
        return
    content = m.get("content")
    if isinstance(content, list):
        if any(b.get("type") == "tool_result" for b in content):
            return
        content = "\n".join(
            b["text"]
            for b in content
            if b.get("type") == "text" and isinstance(b.get("text"), str)
        )
    if (
        role == "user"
        and x.get("promptSource") == "typed"
        and isinstance(content, str)
        and len(content) > 24000
    ):
        content = re.sub(
            r'<pasted_content id="([a-zA-Z0-9_-]+)">.*?</pasted_content id="\1">',
            "[Large pasted context omitted during import]",
            content,
            flags=re.S,
        )
    if (
        not isinstance(content, str)
        or not content.strip()
        or len(content) > 24000
        or "\0" in content
    ):
        return
    if PRIVATE.search(content.replace("\n", " ")):
        return
    stamp = x.get("timestamp", "")
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT[0-9:.+-]+Z?", stamp):
        return
    return role, stamp, content


def import_id(workspace, original):
    return str(
        uuid.uuid5(uuid.NAMESPACE_URL, "cloud-code/" + workspace + "/" + original)
    )


def prepare(root, source, workspace):
    from bridge import unsafe

    sessions = []
    if not source.is_dir() or source.is_symlink():
        return []
    with tempfile.TemporaryDirectory() as tmp:
        scan = Path(tmp).resolve() / "scan"
        scan.mkdir()
        for f in sorted(source.glob("*.jsonl"), key=lambda f: f.stat().st_mtime):
            if f.is_symlink() or not re.fullmatch("[0-9a-f-]{36}", f.stem):
                continue
            sid = import_id(workspace, f.stem)
            turns = []
            with f.open("rb") as stream:
                for line in stream:
                    if len(line) > 500000 or not line.strip():
                        continue
                    try:
                        x = json.loads(line)
                    except (ValueError, UnicodeError):
                        continue
                    if x.get("sessionId") != f.stem:
                        continue
                    turn = parts(x, root)
                    if not turn:
                        continue
                    name = f"{sid}-{len(turns)}.txt"
                    (scan / name).write_text(turn[2])
                    turns.append((name, turn))
            sessions.append((sid, turns))
        blocked = unsafe(scan)
        result = []
        for sid, turns in sessions:
            clean = []
            for name, turn in turns:
                if name in blocked or (not clean and turn[0] != "user"):
                    continue
                clean.append(turn)
            if clean:
                result.append([sid, clean])
        return result


def install(dest, workspace, payload):
    dest.mkdir(parents=True, exist_ok=True, mode=0o700)
    if dest.is_symlink():
        raise RuntimeError("Unsafe history directory")
    count = 0
    for sid, turns in payload:
        if str(uuid.UUID(sid)) != sid or not turns:
            raise ValueError("invalid session")
        target = dest / (sid + ".jsonl")
        if target.exists():
            continue
        parent = None
        with tempfile.NamedTemporaryFile(mode="w", dir=dest) as f:
            for role, stamp, text in turns:
                mid = str(uuid.uuid4())
                row = turn_row(role, stamp, text, mid, parent, sid, workspace)
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                parent = mid
            f.flush()
            when = datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
            os.utime(f.name, (when, when))
            try:
                os.link(f.name, target)
            except FileExistsError:
                continue
            count += 1
    return count


def extend(work, name, d):
    """Continue a server conversation with turns made on the Mac."""
    projects = Path.home() / ".claude/projects"
    dest = projects / key(work / name)
    dest.mkdir(parents=True, exist_ok=True, mode=0o700)
    if dest.is_symlink() or not d["turns"]:
        raise ValueError("invalid conversation")
    lines, parent, sid = [], None, str(uuid.uuid4())
    if d.get("id"):
        if str(uuid.UUID(d["id"])) != d["id"] or not re.fullmatch(
            "cc-[a-z0-9-]{1,58}", d["workspace"]
        ):
            raise ValueError("invalid conversation")
        source = projects / key(work / d["workspace"]) / (d["id"] + ".jsonl")
        for line in source.read_text(errors="replace").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("type") in ("user", "assistant", "system", "attachment"):
                if not row.get("isSidechain"):
                    parent = row.get("uuid") or parent
            elif d["workspace"] != name:
                continue
            if d["workspace"] != name:
                row["sessionId"] = sid
                if "cwd" in row:
                    row["cwd"] = str(work / name)
                lines.append(json.dumps(row, ensure_ascii=False))
        if d["workspace"] == name:
            sid = d["id"]
    moved = "This conversation continued on the Mac and is now back on the server. "
    moved += "Tool output from the Mac is not included. Check files before relying on it."
    last = d["turns"][-1][2]
    for mid, role, stamp, text in [
        *d["turns"],
        (str(uuid.uuid4()), "user", last, "<system-reminder>" + moved + "</system-reminder>"),
    ]:
        if role not in ("user", "assistant"):
            raise ValueError("invalid turn")
        row = turn_row(role, stamp, text, str(uuid.UUID(mid)), parent, sid, work / name)
        if text.startswith("<system-reminder>"):
            row["isMeta"] = True
        lines.append(json.dumps(row, ensure_ascii=False))
        parent = mid
    target = dest / (sid + ".jsonl")
    # One append, so an interrupted write cannot damage what was already there.
    old = target.read_bytes() if target.exists() else b""
    lead = b"" if not old or old.endswith(b"\n") else b"\n"
    with target.open("ab") as f:
        f.write(lead + ("\n".join(lines) + "\n").encode())
    return sid


def turn_row(role, stamp, text, mid, parent, sid, workspace):
    message = dict(role=role, content=text)
    if role == "assistant":
        message.update(
            type="message",
            id="msg_" + mid.replace("-", ""),
            model="imported",
            content=[dict(type="text", text=text)],
            stop_reason="end_turn",
            stop_sequence=None,
            usage=dict(input_tokens=0, output_tokens=0),
        )
    return dict(
        type=role,
        userType="external",
        isSidechain=False,
        uuid=mid,
        parentUuid=parent,
        timestamp=stamp,
        sessionId=sid,
        cwd=str(workspace),
        message=message,
    )


def import_parent(root, state, ssh):
    from policy import local_only

    parent = root.parent
    if (
        parent.parent != Path.home() / "Code"
        or not local_only(parent)
        or local_only(root)
        or not (parent / ".dev.yml").is_file()
        or not (root / ".git").exists()
        or not (state / "git.json").is_file()
        or (state / "active").read_text() != str(root)
    ):
        raise RuntimeError(
            "Run from a prepared Git project listed under its parent's projects."
        )
    projects = Path.home() / ".claude/projects"
    print("Scanning parent history for safe text…", flush=True)
    payload = prepare(parent, projects / key(parent), key(root))
    if not payload:
        raise RuntimeError("No eligible parent conversations.")
    migrate(root, state, ssh)
    count = install(projects / key(root), root, payload)
    remote = [[import_id(state.name, sid), turns] for sid, turns in payload]
    result = sp.run(
        [*ssh, "cloud-history", state.name],
        input=json.dumps(remote).encode(),
        stdout=sp.PIPE,
        check=True,
        timeout=120,
    )
    print(
        f"{len(payload)} eligible sessions. Added {count} on Mac and {int(result.stdout)} on Vultr."
    )


def migrate(root, state, ssh):
    marker = state / "history-v1"
    if marker.exists():
        return
    source = Path.home() / ".claude/projects" / key(root)
    payload = prepare(root, source, state.name)
    if payload:
        result = sp.run(
            [*ssh, "cloud-history", state.name],
            input=json.dumps(payload).encode(),
            stdout=sp.PIPE,
            check=True,
            timeout=120,
        )
        print(
            f"Imported {int(result.stdout)} Mac conversations. Use /resume in Claude.",
            flush=True,
        )
    marker.write_text(str(len(payload)))


if __name__ == "__main__":
    os.umask(0o077)
    name = sys.argv[1]
    if not re.fullmatch("cc-[a-z0-9-]{1,58}", name):
        sys.exit(2)
    root = Path.home() / ".local/share/cloud-code/work" / name
    if not root.is_dir() or root.resolve() != root:
        sys.exit(2)
    payload = json.load(sys.stdin)
    if isinstance(payload, dict):
        print(extend(root.parent, name, payload))
    else:
        print(install(Path.home() / ".claude/projects" / key(root), root, payload))
