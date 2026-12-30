"""Fast-forward a branch whose files already arrived through sync."""

import os
import subprocess as sp
import tempfile


def git(root, *args):
    return sp.check_output(["git", "-C", root, *args], text=True, timeout=120).rstrip(
        "\n"
    )


def advance(root, ref, sha, excluded=lambda path: False):
    old = git(root, "rev-parse", "HEAD")
    if old == sha:
        return

    def ok(*args, env=None):
        return (
            sp.run(["git", "-C", root, *args], env=env, stdout=sp.DEVNULL).returncode
            == 0
        )

    if not ok("merge-base", "--is-ancestor", old, sha):
        raise RuntimeError("History diverged. Review " + ref)
    # Only move the index once all changed files already match. Never write a working file.
    if not ok("diff", "--cached", "--quiet", "HEAD", "--"):
        raise RuntimeError("Staged changes. Review " + ref)
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=tmp + "/index")
        changed = git(
            root, "diff", "--no-renames", "--name-only", "-z", old, sha
        ).split("\0")[:-1]
        # Excluded files never sync, so they cannot be compared here.
        shared = [p for p in changed if not excluded(p)]
        if not ok("read-tree", sha, env=env) or (
            shared
            and not ok(
                "--literal-pathspecs", "diff", "--quiet", sha, "--", *shared, env=env
            )
        ):
            raise RuntimeError("Waiting for matching source files for " + ref)
        for p in git(
            root,
            "diff",
            "--no-renames",
            "--diff-filter=D",
            "--name-only",
            "-z",
            old,
            sha,
        ).split("\0")[:-1]:
            if os.path.lexists(root / p):
                raise RuntimeError("Local file retained. Review " + ref)
    if git(root, "symbolic-ref", "HEAD") != ref:
        raise RuntimeError("Branch changed")
    if not ok("read-tree", "-i", "-m", old, sha):
        raise RuntimeError("Index changed")
    try:
        git(root, "update-ref", "-m", "remote Claude fast-forward", ref, sha, old)
    except sp.CalledProcessError:
        ok("read-tree", "-i", "-m", sha, old)
        raise
    tracked = set(git(root, "ls-files", "-z").split("\0"))
    missing = [
        p
        for p in changed
        if excluded(p) and p in tracked and not os.path.lexists(root / p)
    ]
    if missing:
        git(root, "update-index", "--skip-worktree", "--", *missing)
