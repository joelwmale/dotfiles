"""Worktree discovery and friendly DNS labels. No shell evaluation of branch names."""

import os
import re
import subprocess as sp
from pathlib import Path


def label(text):
    return (
        re.sub("[^a-z0-9]+", "-", text.lower()).strip("-")[:50].rstrip("-") or "project"
    )


def suggest(project, branch, primary, folder):
    if primary and branch in ("main", "master", "folder"):
        return label(project)
    match = re.search(
        r"(?i)(?:^|[^a-z0-9])([a-z]{2,5})[-_]?(\d+)(?!\d)", branch or folder
    )
    if match:
        return label("".join(match.groups()))
    return label(project + "-" + branch if branch else folder)


def select(rows, query):
    matches = [r for r in rows if query in (r[0], r[1], Path(r[0]).name)]
    if not matches:
        matches = [
            r
            for r in rows
            if r[2] == label(query).replace("-", "") or r[2] == label(query)
        ]
    if len(matches) != 1:
        raise ValueError("Use a unique folder or branch from claude-preview --list.")
    return matches[0]


def worktrees(root):
    if not (root / ".git").exists():
        return label(root.name), [(str(root), "folder", label(root.name))]
    raw = sp.check_output(["git", "-C", root, "worktree", "list", "--porcelain", "-z"])
    items = []
    for record in os.fsdecode(raw).split("\0\0"):
        fields = {
            f.partition(" ")[0]: f.partition(" ")[2] for f in record.split("\0") if f
        }
        if "worktree" not in fields or "bare" in fields:
            continue
        items.append(
            (
                Path(fields["worktree"]).resolve(),
                fields.get("branch", "").removeprefix("refs/heads/"),
            )
        )
    primary = items[0][0]
    project = label(primary.name)
    return project, [
        (str(path), branch, suggest(project, branch, path == primary, path.name))
        for path, branch in items
        if path.is_dir()
    ]
