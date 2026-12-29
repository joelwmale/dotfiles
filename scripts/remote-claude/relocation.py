"""Validate a Mac-only workspace alias after a checkout moves."""

import json
import re


def resolve(base, alias, root, branch, host, git):
    name = alias.read_text().strip()
    if not re.fullmatch(r"cc-[a-z0-9-]{1,58}", name):
        raise RuntimeError("Invalid workspace alias")
    state = base / name
    config = json.loads((state / "git.json").read_text())
    if (
        state.is_symlink()
        or (state / "active").read_text() != str(root)
        or config["host"] != host
        or branch != "refs/heads/" + config["branch"]
        or git(root, "remote", "get-url", "origin") != config["local"]
    ):
        raise RuntimeError("Moved checkout no longer matches the original workspace")
    return name
