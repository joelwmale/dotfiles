#!/usr/bin/env python3
"""Build a read-only snapshot of managed workspaces outside their web roots."""

import datetime as dt
import json
import os
import re
import subprocess as sp
import time
import sys
import shutil
from pathlib import Path

base = Path.home() / ".local/share/cloud-code"
public = base / "board/public"
work = base / "work"
registry = base / "previews"
cache = base / "board/pulls.json"
identity = re.compile(r"cc-[a-z0-9-]{1,58}")
repo_url = re.compile(r"https://github\.com/([a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+)")
os.umask(0o077)


def run(*cmd, cwd=None, timeout=6):
    try:
        r = sp.run(
            cmd,
            stdout=sp.PIPE,
            stderr=sp.DEVNULL,
            cwd=cwd,
            timeout=timeout,
            env=dict(os.environ, GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0"),
        )
        if r.returncode == 0:
            return r.stdout.decode(errors="replace").rstrip("\n")
    except (OSError, sp.TimeoutExpired):
        pass
    return None


def read(file):
    try:
        return json.loads(file.read_text())
    except (OSError, ValueError):
        return {}


def save(file, payload, visible=False):
    tmp = file.with_suffix(".new")
    tmp.write_text(json.dumps(payload))
    if visible:
        tmp.chmod(0o644)
    tmp.replace(file)


def checks(items):
    states = {
        x.get("conclusion") or x.get("state") or x.get("status") for x in items or []
    }
    if states & {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED"}:
        return "Failed"
    if not states:
        return ""
    return "Passed" if states <= {"SUCCESS", "SKIPPED", "NEUTRAL"} else "Pending"


def pulls(repo, memo):
    previous = memo.get(repo, {})
    if time.time() - previous.get("at", 0) < 180:
        return previous
    result = run(
        "gh",
        "pr",
        "list",
        "-R",
        repo,
        "--limit",
        "75",
        "--json",
        "number,headRefName,isCrossRepository,isDraft,statusCheckRollup,reviewDecision",
        timeout=12,
    )
    if result is None:
        return {"failed": True}
    rows = {}
    for p in json.loads(result):
        if p["isCrossRepository"]:
            continue
        rows[p["headRefName"]] = dict(
            number=int(p["number"]),
            checks=checks(p.get("statusCheckRollup")),
            draft=p["isDraft"],
            review=p.get("reviewDecision", ""),
        )
    memo[repo] = dict(at=int(time.time()), rows=rows)
    return memo[repo]


def project_label(project):
    labels = read(base / "project-labels.json")
    label = (
        labels.get(project)
        or project.replace("-", " ").replace("_", " ").strip().capitalize()
    )
    return " ".join(label.split())[:64] or "Workspace"


def launch_label(key):
    if not identity.fullmatch(key):
        raise ValueError("Invalid workspace")
    root = work / key
    name = run("git", "config", "cloud.project", cwd=root) or key[3:-13]
    branch = run("git", "branch", "--show-current", cwd=root) or run(
        "git", "rev-parse", "--short", "HEAD", cwd=root
    )
    return project_label(name) + (" · " + branch[:80] if branch else "")


def bridge_id(key, pid):
    if not pid.isdecimal() or not identity.fullmatch(key):
        return None
    try:
        metadata = read(Path.home() / ".claude/sessions" / (pid + ".json"))
        start = (Path("/proc") / pid / "stat").read_text().rsplit(")", 1)[1].split()[19]
        if (
            str(metadata.get("pid")) != pid
            or str(metadata.get("procStart")) != start
            or metadata.get("cwd") != str(work / key)
        ):
            return None
        bridge = metadata.get("bridgeSessionId")
        if isinstance(bridge, str) and re.fullmatch(
            r"session_[a-zA-Z0-9]{12,100}", bridge
        ):
            return bridge
    except (OSError, IndexError, AttributeError):
        pass
    return None


def sessions():
    output = run(
        "tmux",
        "-L",
        "cloud-code",
        "list-panes",
        "-a",
        "-F",
        "#{session_name} #{pane_id} #{session_attached} #{pane_dead} #{pane_pid}",
    )
    result = {}
    for row in (output or "").splitlines():
        key, pane, clients, dead, pid = row.rsplit(" ", 4)
        name = key.removeprefix("codex-")
        if not identity.fullmatch(name) or dead == "1":
            continue
        # Only classify known UI indicators. Never write captured text to disk.
        screen = (
            run(
                "tmux",
                "-L",
                "cloud-code",
                "capture-pane",
                "-p",
                "-S",
                "-14",
                "-t",
                pane,
            )
            or ""
        )
        tail = "\n".join(screen.strip().splitlines()[-12:]).lower()
        state = "Running"
        if re.search(
            r"do you want to (?:proceed|allow)|would you like to run the following command|enter to confirm|esc to cancel.*tab to amend",
            tail,
        ):
            state = "Approval"
        elif "esc to interrupt" in tail or "esc to stop" in tail:
            state = "Working"
        result.setdefault(name, []).append(
            dict(
                name="Codex" if key != name else "Claude",
                state=state,
                attached=int(clients) > 0,
                bridge=bridge_id(name, pid) if key == name else None,
            )
        )
    return result


def traffic(root, git):
    raw = git(
        "status", "--porcelain=v1", "--no-renames", "-z", "--untracked-files=normal"
    )
    if raw is None:
        return None
    stats = {}
    for line in (
        git(
            "diff",
            "--numstat",
            "--no-renames",
            "--no-ext-diff",
            "--no-textconv",
            "-z",
            "HEAD",
            "--",
        )
        or ""
    ).split("\0"):
        parts = line.split("\t", 2)
        if len(parts) == 3 and parts[0].isdigit():
            stats[parts[2]] = [int(parts[0]), int(parts[1])]
    names = [x for x in raw.split("\0") if x]
    sensitive = re.compile(
        r"(?i)(?:^|/)(?:\.env[^/]*|credentials[^/]*|secrets?[^/]*|[^/]*\.(?:pem|key|sql|db|sqlite3?)(?:\.gz)?)(?:/|$)"
    )
    visible = [x for x in names if not sensitive.search(x[3:])]
    return dict(
        total=len(names),
        files=[
            dict(path=x[3:], kind=x[:2].strip(), counts=stats.get(x[3:]))
            for x in visible[:100]
        ],
        added=sum(x[0] for x in stats.values()),
        removed=sum(x[1] for x in stats.values()),
    )


def turn(key):
    """When Claude last finished or asked something, from cloud-event."""
    try:
        stamp, kind = (base / "events" / key).read_text().split()
        return dict(at=int(stamp) // 10**9, kind=kind)
    except (OSError, ValueError):
        return None


def failure(name):
    """The first recorded error line, shortened, for a failed preview."""
    lines = read(registry / (name + ".problem")).get("lines") or []
    return str(lines[1] if len(lines) > 1 else lines[0])[:160] if lines else ""


def host():
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        name, value = line.split(":")
        memory[name] = int(value.split()[0])
    total, _, free = shutil.disk_usage(base)
    return dict(
        memory=round(100 * (1 - memory["MemAvailable"] / memory["MemTotal"])),
        load=round(100 * os.getloadavg()[0] / (os.cpu_count() or 1)),
        disk=round(100 * (1 - free / total)),
    )


def preview(name, root, domain):
    meta = read(registry / (name + ".json"))
    if meta.get("root") == str(root) and re.fullmatch(
        "[a-z0-9-]+", meta.get("slug", "")
    ):
        url = "https://" + meta["slug"] + "." + domain
        status = run(
            "curl",
            "-sS",
            "--max-time",
            "4",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code}",
            url + "/",
        )
        return dict(
            url=url, state="Ready" if status and status[0] in "23" else "Check preview"
        )
    if (registry / (name + ".log")).exists():
        running = run("systemctl", "--user", "is-active", "cloud-prepare-" + name)
        if running == "active":
            return dict(state="Building")
        return dict(state="Build failed", error=failure(name))
    return dict(state="No preview")


def collect():
    domain = (base / "domain").read_text().strip()
    if not re.fullmatch("[a-z0-9.-]+", domain):
        raise ValueError("Invalid domain")
    agents = sessions()
    memo = read(cache)
    cards = []
    for root in sorted(work.iterdir()):
        key = root.name
        if (
            not identity.fullmatch(key)
            or root.is_symlink()
            or not (base / (key + ".ready")).is_file()
        ):
            continue

        def git(*args):
            return run("git", "-c", "core.fsmonitor=false", *args, cwd=root)

        origin = git("remote", "get-url", "origin") or ""
        match = repo_url.fullmatch(origin)
        repo = match[1].removesuffix(".git") if match else ""
        branch = (
            git("branch", "--show-current") or git("rev-parse", "--short", "HEAD") or ""
        )
        project = git("config", "cloud.project") or key[3:-13]
        info = pulls(repo, memo) if repo and branch else {}
        commit = (git("log", "-1", "--format=%h %ct") or "").split()
        change = traffic(root, git) if branch else None
        pending = (
            git("rev-list", "--count", "HEAD", "--not", "--remotes=origin")
            if branch
            else None
        )
        cards.append(
            dict(
                key=key,
                pending=int(pending) if pending and pending.isdigit() else None,
                project=project_label(project),
                branch=branch,
                repo=repo,
                pr=info.get("rows", {}).get(branch),
                githubError=bool(info.get("failed")),
                agents=agents.get(key, []),
                turn=turn(key),
                preview=preview(key, root, domain),
                changes=change,
                commit=commit[0] if commit else "",
                when=int(commit[1]) if len(commit) == 2 else 0,
            )
        )
    save(cache, memo)
    save(
        public / "state.json",
        dict(
            time=int(dt.datetime.now().timestamp()),
            cards=cards,
            host=host(),
            freeGiB=round(shutil.disk_usage(base).free / 2**30, 1),
        ),
        True,
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--label"]:
        print(launch_label(sys.argv[2]))
    elif sys.argv[1:2] == ["--state"]:
        claude = [a for a in sessions().get(sys.argv[2], []) if a["name"] == "Claude"]
        print(claude[0]["state"] if claude else "None")
    else:
        collect()
