"""List a folder's Claude conversations. Runs here and, piped over SSH, on the server."""

import json
import re
import sys
from pathlib import Path


def folder(root):
    return Path.home() / ".claude/projects" / re.sub("[^a-zA-Z0-9]", "-", str(root))


def spoken(row):
    """The text of a real turn, or None for tool output and housekeeping."""
    if row.get("type") not in ("user", "assistant") or not row.get("timestamp"):
        return None
    if row.get("isMeta") or row.get("isSidechain") or row.get("isCompactSummary"):
        return None
    message = row.get("message") or {}
    if message.get("model") == "<synthetic>":
        return None
    text = message.get("content")
    if isinstance(text, list):
        text = " ".join(b.get("text", "") for b in text if b.get("type") == "text")
    if not isinstance(text, str) or not text.strip():
        return None
    return None if row["type"] == "user" and text.lstrip()[0] == "<" else text


def rows(path):
    with open(path, errors="replace") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def read(path, known=frozenset()):
    """Summarise one conversation. `known` holds row ids from the other computer."""
    chat, ids, after, common = None, [], 0, None
    for row in rows(path):
        ident = row.get("uuid")
        if ident:
            ids.append(ident)
            if ident in known:
                common, after = ident, 0
        text = spoken(row)
        if text is None:
            continue
        if chat is None:
            if str(row.get("entrypoint", "")).startswith("sdk"):
                return None, []
            chat = dict(id=Path(path).stem, path=str(path), first="", last="")
        if ident not in known:
            after += 1
        chat["turn"] = row["timestamp"]
        if row["type"] == "user":
            chat["first"] = chat["first"] or text[:200]
            chat["last"] = text[:200]
    if chat is None or not chat["first"]:
        return None, []
    # `after` counts turns made since the two copies were last the same.
    return dict(chat, common=common, after=after), ids


def newest(root, known=frozenset(), limit=6):
    found = []
    files = [f for f in folder(root).glob("*.jsonl") if not f.is_symlink()]
    for f in sorted(files, key=lambda f: -f.stat().st_mtime)[:limit]:
        chat, _ = read(f, known)
        if chat:
            found.append(chat)
    return sorted(found, key=lambda c: c["turn"], reverse=True)


if __name__ == "__main__":
    ask = json.load(sys.stdin)
    work = Path.home() / ".local/share/cloud-code/work"
    out = [
        dict(chat, workspace=name)
        for name in ask["names"]
        for chat in newest(work / name, frozenset(ask["known"]))
    ]
    print(json.dumps(sorted(out, key=lambda c: c["turn"], reverse=True)))
