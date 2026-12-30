#!/usr/bin/env python3
"""Mirror the Mac's Claude instructions, skills, agents and hooks to the server."""

import hashlib
import io
import json
import subprocess as sp
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLDERS = ("rules", "agents", "hooks", "skills")
SKIP = {"__pycache__", ".DS_Store", ".git", "node_modules"}
LIMIT = 2 * 1024 * 1024


def collect(claude):
    """Return {relative path: file}. skills/synced belongs to Claude Code itself."""
    files = {"CLAUDE.md": claude / "CLAUDE.md"}
    if (claude / "statusline.sh").is_file():
        files["statusline.sh"] = claude / "statusline.sh"
    for folder in FOLDERS:
        root = (claude / folder).resolve()
        for path in sorted(root.rglob("*")):
            relative = Path(folder) / path.relative_to(root)
            if (
                path.is_symlink()
                or not path.is_file()
                or SKIP & set(relative.parts)
                or relative.parts[:2] == ("skills", "synced")
                or relative.parts[1].startswith(".")
            ):
                continue
            if path.stat().st_size > LIMIT:
                raise RuntimeError(f"Too large to send: {relative}")
            files[str(relative)] = path
    return files


def server_settings(settings, guard):
    """Keep only what means the same on Linux. Model, theme and plugins stay local."""
    hooks = {event: list(groups) for event, groups in settings.get("hooks", {}).items()}
    for event, groups in guard["hooks"].items():
        hooks.setdefault(event, []).extend(groups)
    return {
        "attribution": settings.get("attribution", {}),
        "deny": settings.get("permissions", {}).get("deny", []),
        "soft_deny": settings.get("autoMode", {}).get("soft_deny", []),
        "hooks": hooks,
        "statusLine": settings.get("statusLine"),
    }


def bundle(claude):
    settings = json.loads((claude / "settings.json").read_text())
    guard = json.loads((HERE / "guard-hooks.json").read_text())
    entries = {
        name: (path.read_bytes(), 0o700 if path.stat().st_mode & 0o100 else 0o600)
        for name, path in collect(claude).items()
    }
    managed = json.dumps(server_settings(settings, guard), sort_keys=True)
    entries["managed-settings.json"] = (managed.encode(), 0o600)
    digest = hashlib.sha256()
    for name, (data, mode) in sorted(entries.items()):
        digest.update(f"{name}\0{mode}\0{len(data)}\0".encode() + data)
    return entries, digest.hexdigest()


def scan(entries):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        for name, (data, _) in entries.items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        result = sp.run(
            ["gitleaks", "dir", "--config", HERE / "scanner.toml", "--no-banner"]
            + ["--redact", "--report-format", "json", "--report-path", "-"]
            + ["--log-level", "error", str(root)],
            capture_output=True,
            timeout=120,
        )
        if result.returncode == 1:
            names = {
                Path(m["File"]).resolve().relative_to(root).as_posix()
                for m in json.loads(result.stdout)
            }
            raise RuntimeError("Possible secret in " + ", ".join(sorted(names)))
        if result.returncode:
            raise RuntimeError("Gitleaks unavailable or failed")


def push(claude, base, ssh):
    """Send the config if it changed since the last successful push."""
    entries, digest = bundle(claude)
    sent = base / "config-sent"
    if sent.is_file() and sent.read_text() == digest:
        return False
    scan(entries)
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as archive:
        for name, (content, mode) in entries.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(content), mode
            archive.addfile(info, io.BytesIO(content))
    result = sp.run(
        [*ssh, ".local/bin/cloud-config"],
        input=data.getvalue(),
        capture_output=True,
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode().strip() or "Config push failed")
    sent.write_text(digest)
    return True


if __name__ == "__main__":
    for name in bundle(Path.home() / ".claude")[0]:
        sys.stdout.write(name + "\n")
