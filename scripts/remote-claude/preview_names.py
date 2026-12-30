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
    # Server clones live in cc-<project>-<hash> folders and record the real name.
    recorded = sp.run(
        ["git", "-C", root, "config", "--local", "--get", "cloud.project"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    project = label(recorded or primary.name)
    return project, [
        (str(path), branch, suggest(project, branch, path == primary, path.name))
        for path, branch in items
        if path.is_dir()
    ]


def pr_worktree(number, base, home):
    """Fetch an open same-repo PR without touching the synced checkout."""
    import hashlib
    import json

    if not re.fullmatch(r"[1-9][0-9]{0,9}", number):
        raise SystemExit("Usage: cloud-preview --pr NUMBER")

    def output(*args):
        return sp.check_output(args, text=True).strip()

    common = Path(
        output("git", "rev-parse", "--path-format=absolute", "--git-common-dir")
    )
    if common.name != ".git" or common.parent.parent != base / "work":
        raise SystemExit("Start in a managed Git workspace.")
    project = label(output("git", "config", "--local", "cloud.project"))
    origin = output("git", "remote", "get-url", "origin")
    match = re.fullmatch(r"https://github.com/([\w.-]+/[\w.-]+)\.git", origin)
    if not match:
        raise SystemExit("Expected a managed GitHub origin.")
    pr = json.loads(
        output(
            "gh",
            "pr",
            "view",
            number,
            "-R",
            match[1],
            "--json",
            "state,isCrossRepository,headRefOid",
        )
    )
    sha = pr["headRefOid"]
    if (
        pr["state"] != "OPEN"
        or pr["isCrossRepository"] is not False
        or not re.fullmatch("[0-9a-f]{40}", sha)
    ):
        raise SystemExit("Preview requires an open, same-repository PR.")
    output(
        "git",
        "fetch",
        "--no-tags",
        "--no-write-fetch-head",
        "origin",
        f"refs/pull/{number}/head:refs/cloud-preview/{number}/{sha}",
    )
    if output("git", "rev-parse", f"refs/cloud-preview/{number}/{sha}") != sha:
        raise SystemExit("PR changed while fetching. Retry.")
    hint = f"{project[:30].rstrip('-')}-pr-{number}"
    parent = home / "Code/cloud-previews"
    dest = parent / f"{hint}-{sha[:12]}"
    if dest.resolve() != dest:
        raise SystemExit("Redirected preview directory.")
    parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        output("git", "worktree", "add", "--detach", str(dest), sha)

    def git(*args):
        return output("git", "-C", str(dest), *args)

    if (
        not (dest / ".git").is_file()
        or (dest / ".git").is_symlink()
        or Path(git("rev-parse", "--path-format=absolute", "--git-common-dir"))
        != common
        or git("rev-parse", "HEAD") != sha
        or git("branch", "--show-current")
        or git("status", "--porcelain")
    ):
        raise SystemExit("Unexpected or modified PR worktree. Left untouched.")
    name = "cc-pr-" + hashlib.sha256(str(dest).encode()).hexdigest()[:16]
    return dest, name, project, hint
