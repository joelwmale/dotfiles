"""Local safety gate between the real checkout and Mutagen's alpha endpoint."""

import fnmatch
import hashlib
import json
import os
import shutil
import stat
import subprocess as sp
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RULES = (HERE / "exclude").read_text().splitlines()
EXACT = {r.lower() for r in RULES if "*" not in r}
ROOT_RULES = {"/" + r.lstrip("/") for r in EXACT if "/" in r}
GLOBS = [r.lower() for r in RULES if "*" in r]
LIMIT = 16 * 1024 * 1024


def excluded_path(rel):
    path = "/" + rel.lower()
    return any(path == rule or path.startswith(rule + "/") for rule in ROOT_RULES)


def allowed(name):
    n = name.lower()
    return (
        n != ".dev.yml"
        and n not in EXACT
        and not any(fnmatch.fnmatchcase(n, g) for g in GLOBS)
    )


def files(root):
    if root.is_symlink() or not root.is_dir():
        raise RuntimeError("Missing or redirected sync root")

    def fail(err):
        raise err

    for folder, dirs, names in os.walk(root, onerror=fail):
        parent = Path(folder)
        prefix = parent.relative_to(root)
        dirs[:] = [
            d
            for d in dirs
            if allowed(d)
            and not excluded_path(str(prefix / d))
            and not (parent / d).is_symlink()
        ]
        for name in names:
            rel = str(prefix / name)
            if allowed(name) and not excluded_path(rel):
                yield rel


def fingerprint(path, cache):
    try:
        s = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(s.st_mode) or s.st_size > LIMIT:
        return None
    key = str(path)
    stamp = [s.st_ino, s.st_ctime_ns, s.st_mtime_ns, s.st_size, s.st_mode]
    if cache.get(key, [None])[0] != stamp:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        cache[key] = [stamp, digest + ("x" if s.st_mode & 0o111 else "-")]
    return cache[key][1]


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data))
    temp.replace(path)


def unsafe(root):
    # Scan immutable candidates outside both repositories and ignore project overrides.
    if not any(root.iterdir()):
        return set()
    blocked = set()
    for p in root.rglob("*"):
        if p.is_file():
            with p.open("rb") as f:
                if f.read(16).startswith(
                    (b"SQLite format 3", b"PGDMP", b"-- MySQL dump")
                ):
                    blocked.add(str(p.relative_to(root)))
    result = sp.run(
        [
            "gitleaks",
            "dir",
            "--config",
            HERE / "scanner.toml",
            "--no-banner",
            "--redact",
            "--ignore-gitleaks-allow",
            "--report-format",
            "json",
            "--report-path",
            "-",
            "--log-level",
            "error",
            str(root),
        ],
        cwd=root.parent,
        env={"PATH": os.environ["PATH"], "HOME": str(root.parent)},
        capture_output=True,
        timeout=120,
    )
    if result.returncode == 1:
        matches = json.loads(result.stdout)
        if not matches:
            raise RuntimeError("Scanner failed without findings")
        for match in matches:
            f = Path(match["File"])
            name = f.relative_to(root) if f.is_absolute() else f
            if not (root / name).is_file():
                raise RuntimeError("Unexpected scanner path")
            blocked.add(str(name))
    elif result.returncode:
        raise RuntimeError("Gitleaks unavailable or failed")
    return blocked


def safe_parent(root, rel):
    path = root / rel
    if path.resolve() != path:
        raise RuntimeError("Symlink or redirected path: " + rel)
    return path


def reconcile(local, mirror, state, guard=None):
    index = state / "index.json"
    old, cache = json.loads(index.read_text()) if index.exists() else ({}, {})
    if old and (not any(local.iterdir()) or not any(mirror.iterdir())):
        raise RuntimeError("Empty sync endpoint, refusing bulk removal")
    if (local / ".git").exists():

        def git(*args, data=None):
            return sp.check_output(["git", "-C", local, *args], input=data)

        live = set(
            os.fsdecode(i)
            for i in git(
                "ls-files", "-z", "--cached", "--others", "--exclude-standard"
            ).split(b"\0")
            if i
        )
        # Never let a gitignored file arrive via the other side either.
        candidates = set(files(mirror)) | set(old)
        raw = b"".join(os.fsencode(i) + b"\0" for i in candidates - live)
        ignored = set()
        if raw:
            r = sp.run(
                ["git", "-C", local, "check-ignore", "--stdin", "-z"],
                input=raw,
                stdout=sp.PIPE,
            )
            if r.returncode not in (0, 1):
                raise RuntimeError("git check-ignore failed")
            ignored = {os.fsdecode(i) for i in r.stdout.split(b"\0") if i}
        names = (live | candidates) - ignored
    else:
        names = set(files(local)) | set(files(mirror)) | set(old)
    issues, changes = [], []
    updated = dict(old)
    blocked_path = state / "blocked.json"
    blocked = json.loads(blocked_path.read_text()) if blocked_path.exists() else {}
    pending = {}
    with tempfile.TemporaryDirectory(dir=state) as tmp:
        scan = Path(tmp) / "scan"
        scan.mkdir()
        for rel in sorted(names):
            parts = Path(rel).parts
            if not parts or Path(rel).is_absolute() or ".." in parts:
                raise RuntimeError("Invalid path")
            if not all(allowed(k) for k in parts) or excluded_path(rel):
                continue
            a, b = local / rel, mirror / rel
            if a.is_symlink() or b.is_symlink() or a.is_dir() or b.is_dir():
                continue
            a = safe_parent(local, rel)
            b = safe_parent(mirror, rel)
            x, y = fingerprint(a, cache), fingerprint(b, cache)
            if (x is None and a.exists()) or (y is None and b.exists()):
                continue
            if blocked.get(rel) == [x, y]:
                pending[rel] = [x, y]
                continue
            if x == y:
                if x is None:
                    updated.pop(rel, None)
                else:
                    updated[rel] = x
                continue
            if x != old.get(rel) and y != old.get(rel):
                issues.append("Both sides changed: " + rel)
                continue
            src, dst, new, before = (a, b, x, y) if y == old.get(rel) else (b, a, y, x)
            staged = scan / rel
            if new:
                staged.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, staged)
                staged.chmod(0o700 if new.endswith("x") else 0o600)
                if fingerprint(staged, {}) != new:
                    raise RuntimeError("Source changed while copying")
            changes.append((src, dst, new, before, staged, rel))
        flagged = unsafe(scan)
        if sum(not c[2] for c in changes) > max(12, len(old) // 4):
            return issues + ["Bulk deletion blocked. Review both endpoints."]
        if guard and changes:
            guard()
        for src, dst, new, before, staged, rel in changes:
            if rel in flagged:
                pending[rel] = [new, before] if src == local / rel else [before, new]
                continue
            if fingerprint(dst, {}) != before or fingerprint(src, {}) != new:
                issues.append("Changed during sync: " + rel)
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            if before and dst == local / rel:
                backup = state / "undo" / str(time.time_ns()) / rel
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, backup)
            if new:
                if before:
                    if dst == local / rel:
                        # Preserve local read/write bits while following executable changes.
                        staged.chmod(
                            (dst.stat().st_mode & 0o666)
                            | (0o100 if new.endswith("x") else 0)
                        )
                    staged.replace(dst)
                else:
                    os.link(staged, dst)
                updated[rel] = new
            else:
                dst.unlink()
                updated.pop(rel, None)
    if updated != old or not index.exists():
        save(index, [updated, cache])
    if pending != blocked:
        save(blocked_path, pending)
    return issues + ["Quarantined: " + k for k in pending]
