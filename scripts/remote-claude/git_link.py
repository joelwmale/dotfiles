"""Exchange Git objects through SSH, leaving working files to the guarded bridge."""

import json
import os
import re
import subprocess as sp
import tempfile
from pathlib import Path

from bridge import reconcile, save
from preview_names import worktrees


def git(root, *args):
    return sp.check_output(["git", "-C", root, *args], text=True, timeout=120).rstrip(
        "\n"
    )


def branch(root):
    return git(root, "branch", "--show-current")


def prepare(root, state, ssh):
    if not (root / ".git").exists() or (state / "linked.json").exists():
        return
    url = git(root, "remote", "get-url", "origin")
    if not re.fullmatch(
        r"(?:git@github.com:|https://github.com/|ssh://git@github.com/)[\w.-]+/[\w.-]+",
        url,
    ):
        raise RuntimeError("Requires a GitHub origin")
    repo = sp.check_output(
        [
            "gh",
            "repo",
            "view",
            re.split(r"github\.com[:/]", url)[1].removesuffix(".git"),
            "--json",
            "nameWithOwner",
            "--jq",
            ".nameWithOwner",
        ],
        cwd=root,
        text=True,
        timeout=20,
    ).strip()
    payload = dict(
        name=state.name,
        repo=repo,
        project=worktrees(root)[0],
        sha=git(root, "rev-parse", "HEAD"),
        branch=branch(root),
        author=git(root, "config", "user.name"),
        email=git(root, "config", "user.email"),
        deleted=git(root, "ls-files", "--deleted", "-z").split("\0"),
        hooks=sp.run(
            ["git", "-C", root, "config", "--get", "core.hooksPath"],
            capture_output=True,
            text=True,
        ).stdout.strip()
        == ".githooks",
    )
    sp.run(
        [*ssh, "cloud-git", "prepare"],
        input=json.dumps(payload),
        text=True,
        check=True,
        timeout=300,
    )
    save(
        state / "git.json",
        dict(
            origin="https://github.com/" + repo + ".git",
            local=url,
            branch=payload["branch"],
            host=ssh[-1],
        ),
    )


def advance(root, ref, sha):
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
        if not ok("read-tree", sha, env=env) or not ok(
            "--literal-pathspecs", "diff", "--quiet", sha, "--", *changed, env=env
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


def recover(base, ssh, remote, locate, lock, connect):
    from policy import local_only

    roots = {}
    for cfg in base.glob("cc-*/git.json"):
        d = json.loads(cfg.read_text())
        if d["host"] == ssh[-1] and (cfg.parent / "active").exists():
            if not local_only(Path((cfg.parent / "active").read_text())):
                roots[cfg.parent.name] = d
    if not roots:
        return
    data = json.loads(
        sp.check_output(
            [*ssh, "cloud-git", "inventory"],
            input=json.dumps(list(roots)),
            text=True,
            timeout=35,
        )
    )
    errors = []
    for key, d in roots.items():
        try:
            root = Path((base / key / "active").read_text())
            if (
                not root.is_dir()
                or git(root, "remote", "get-url", "origin") != d["local"]
                or data.get(key, {}).get("origin") != d["origin"]
            ):
                raise RuntimeError("Missing checkout or changed origin")
            group = data[key]
            if group.get("unmanaged"):
                errors.append(
                    key
                    + " has unmanaged worktrees. Only committed refs return for those. Use cloud-git start."
                )
            prefix = "refs/remotes/vultr-" + key + "/"
            if any(
                git(root, "for-each-ref", "--format=%(objectname)", prefix + b) != s
                for b, s in group["heads"].items()
            ):
                git(
                    root,
                    "fetch",
                    "--no-tags",
                    "--no-recurse-submodules",
                    "--no-write-fetch-head",
                    ssh[-1] + ":" + remote + key,
                    "+refs/heads/*:" + prefix + "*",
                )
            for name, b in group["trees"].items():
                try:
                    if not re.fullmatch("cc-[a-z0-9-]{1,58}", name) or not re.fullmatch(
                        r"[a-zA-Z0-9_][a-zA-Z0-9_./-]*", b
                    ):
                        raise RuntimeError("Unexpected worktree")
                    sha = group["heads"][b]
                    if git(root, "rev-parse", "--verify", prefix + b) != sha:
                        raise RuntimeError("Branch changed during fetch")
                    state = base / name
                    state.mkdir(exist_ok=True)
                    if state.is_symlink() or (
                        name != key and (state / "git.json").exists()
                    ):
                        raise RuntimeError("State collision")
                    with lock(state):
                        if name == key:
                            path = root
                            if b != d["branch"]:
                                raise RuntimeError("Server switched branch")
                        else:
                            path = root.parent / ("vultr-" + name[3:])
                            marker = state / "linked.json"
                            if not marker.exists():
                                if os.path.lexists(path) or git(
                                    root, "branch", "--list", b
                                ):
                                    raise RuntimeError(
                                        "Existing branch or directory. Review "
                                        + prefix
                                        + b
                                    )
                                git(
                                    root,
                                    "-c",
                                    "core.hooksPath=/dev/null",
                                    "worktree",
                                    "add",
                                    "--no-track",
                                    "-b",
                                    b,
                                    path,
                                    sha,
                                )
                                save(
                                    marker,
                                    dict(
                                        path=str(path),
                                        branch=b,
                                        parent=key,
                                        host=ssh[-1],
                                    ),
                                )
                            if json.loads(marker.read_text()) != dict(
                                path=str(path), branch=b, parent=key, host=ssh[-1]
                            ):
                                raise RuntimeError("Worktree mapping changed")
                        if local_only(path):
                            continue
                        if locate(path) != (path, name) or branch(path) != b:
                            raise RuntimeError("Checkout moved or switched")
                        if name != key and not (state / "active").exists():
                            if not (state / "index.json").exists():
                                if git(path, "status", "--porcelain"):
                                    raise RuntimeError("New checkout changed")
                                with tempfile.TemporaryDirectory(dir=state) as tmp:
                                    if any(
                                        not issue.startswith("Quarantined:")
                                        for issue in reconcile(path, Path(tmp), state)
                                    ):
                                        raise RuntimeError(
                                            "Check new checkout quarantine before resuming"
                                        )
                            connect(path, state)
                        if (state / "error").exists():
                            raise RuntimeError(
                                "Resolve source sync error before updating Git"
                            )
                        advance(path, "refs/heads/" + b, sha)
                        print(b, sha[:9], path)
                except (
                    RuntimeError,
                    OSError,
                    sp.SubprocessError,
                    ValueError,
                    KeyError,
                ) as e:
                    errors.append(name + " " + str(e))
        except (RuntimeError, OSError, sp.SubprocessError, ValueError, KeyError) as e:
            errors.append(key + " " + str(e))
    if errors:
        raise RuntimeError("\n".join(errors))
