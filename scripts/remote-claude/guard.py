#!/usr/bin/env python3
"""Claude hooks for server sessions: fixed branches and current instructions.

  pre     PreToolUse on Bash   refuse commands that change a synced folder's branch
  post    PostToolUse on Bash  report a switch that slipped past, such as from a script
  start   SessionStart         note which instructions the session loaded
  prompt  UserPromptSubmit     hand a running session instructions changed since then
"""

import hashlib
import json
import os
import re
import shlex
import subprocess as sp
import sys
from pathlib import Path

GIT_VALUE_FLAGS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
LEADING_WORDS = {"!", "{", "if", "then", "elif", "else", "while", "until", "do"}
LEADING_WORDS |= {"command", "exec", "env", "time", "nohup"}
CREATE_FLAGS = {"-b", "-B", "-c", "-C", "--create", "--force-create", "--orphan"}
CREATE_FLAGS |= {"--detach", "-d"}


def configure(home):
    global HOME, BASE, WORK
    HOME = Path(home)
    BASE = HOME / ".local/share/cloud-code"
    WORK = BASE / "work"


configure(Path.home())


def git(root, *args):
    p = sp.run(["git", "-C", root, *args], capture_output=True, text=True, timeout=5)
    return p.stdout.strip() if p.returncode == 0 else None


def managed(directory):
    """Return (folder, its fixed branch), or None outside the synced folders."""
    if directory is None or not Path(directory).is_dir():
        return None
    path = Path(directory).resolve()
    if WORK not in path.parents:
        return None
    root = WORK / path.relative_to(WORK).parts[0]
    record = BASE / (root.name + ".branch")
    top = git(path, "rev-parse", "--show-toplevel")
    branch = record.read_text().strip() if record.is_file() else ""
    return (root, branch) if branch and top == str(root) else None


def segments(command, cwd):
    """Yield (directory, words) per simple command. Directory is None if unknown."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        tokens = [*lexer, ";"]
    except ValueError:
        return
    stack, words = [], []
    for token in tokens:
        if not set(token) <= set(";&|()\n"):
            words.append(token)
            continue
        while words and (words[0] in LEADING_WORDS or re.match(r"\w+=", words[0])):
            words.pop(0)
        if words and Path(words[0]).name in ("timeout", "claude-timeout"):
            words = words[words.index("--") + 1 :] if "--" in words else words[2:]
        if words and words[0] == "cd":
            cwd = move(cwd, words[1] if len(words) > 1 else "~")
        elif words:
            yield cwd, words
        words = []
        for char in token:
            if char == "(":
                stack.append(cwd)
            elif char == ")" and stack:
                cwd = stack.pop()


def move(cwd, target):
    target = os.path.expanduser(os.path.expandvars(target))
    if "$" in target or "`" in target:
        return None
    if os.path.isabs(target):
        return Path(target)
    return cwd / target if cwd else None


def leaves_branch(root, branch, verb, args):
    if verb == "branch":
        return bool({"-m", "-M", "--move"} & set(args)) and len(
            [a for a in args if not a.startswith("-")]
        ) < 2
    if verb not in ("checkout", "switch"):
        return False
    before = args[: args.index("--")] if "--" in args else args
    if CREATE_FLAGS & set(before):
        return True
    names = [a for a in before if a == "-" or not a.startswith("-")]
    if verb == "checkout" and ("--" in args and args[-1] != "--" or len(names) != 1):
        return False
    if not names or names[0] in (branch, "HEAD"):
        return False
    if verb == "switch" or names[0] == "-":
        return True
    return any(
        git(root, "rev-parse", "--verify", "-q", ref + "^{commit}")
        for ref in (names[0], "refs/remotes/origin/" + names[0])
    )


def refusal(command, cwd):
    for directory, words in segments(command, Path(cwd)):
        tool = Path(words[0]).name
        if tool == "gh" and words[1:3] == ["pr", "checkout"]:
            verb, args = "switch", ["pr"]
        elif tool == "git":
            i = 1
            while i < len(words) and words[i].startswith("-"):
                if words[i] == "-C" and i + 1 < len(words):
                    directory = move(directory, words[i + 1])
                i += 2 if words[i] in GIT_VALUE_FLAGS else 1
            if i >= len(words):
                continue
            verb, args = words[i], words[i + 1 :]
        else:
            continue
        found = managed(directory)
        if found and leaves_branch(*found, verb, args):
            return (
                f"This folder syncs to the Mac and must stay on {found[1]}. For new "
                "work run `cloud-git start BRANCH BASE` and work in the folder it "
                "prints. Do not get around this another way."
            )
    return None


def switched(cwd):
    found = managed(cwd)
    if not found:
        return None
    root, branch = found
    meta = Path(git(root, "rev-parse", "--absolute-git-dir"))
    if any((meta / p).exists() for p in ("rebase-merge", "rebase-apply")):
        return None
    now = git(root, "branch", "--show-current") or "a detached commit"
    return None if now == branch else (root, branch, now)


def instructions():
    files = [BASE / "CLAUDE.md", HOME / ".claude/CLAUDE.md"]
    files += sorted((HOME / ".claude/rules").glob("*.md"))
    return {
        str(f): hashlib.sha256(f.read_bytes()).hexdigest() for f in files if f.is_file()
    }


def setup_problems(cwd, seen):
    """Return new preview or install failures in any folder of this repository."""
    files = sorted((BASE / "previews").glob("*.problem"))
    if not files or not managed(cwd):
        return None
    common = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    texts = []
    for file in files:
        try:
            stamp, data = file.stat().st_mtime_ns, json.loads(file.read_text())
        except (OSError, ValueError):
            continue
        if data["common"] != common or seen.get(file.name) == stamp:
            continue
        seen[file.name] = stamp
        texts.append(
            f"Background setup of {data['root']} failed: {data['message']}\n"
            + "\n".join(data["lines"])
        )
    if not texts:
        return None
    return "\n\n".join(texts) + "\n\nFix it or tell the user, then run cloud-preview."


def context(event, text):
    print(
        json.dumps(
            {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
        )
    )


def run(mode, data):
    cwd = data.get("cwd") or "."
    if mode == "pre":
        reason = refusal((data.get("tool_input") or {}).get("command") or "", cwd)
        if reason:
            print(
                json.dumps(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason": reason,
                        }
                    }
                )
            )
        return
    session = re.sub(r"[^\w-]", "", data.get("session_id") or "unknown")
    folder = BASE / "sessions"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = folder / (session + ".json")
    state = json.loads(file.read_text()) if file.is_file() else {}
    failed = None
    if mode in ("post", "prompt"):
        failed = setup_problems(cwd, state.setdefault("problems", {}))
    if mode == "post":
        problem = switched(cwd)
        now = problem[2] if problem else None
        if now == state.get("switched") and not failed:
            return
        texts = [failed] if failed else []
        if problem and now != state.get("switched"):
            root, branch, now = problem
            texts.append(
                f"{root} syncs to the Mac and must stay on {branch}, but is on {now}. "
                "Stop and tell the user. Do not discard edits or commits. Move the "
                f"work to a `cloud-git start` folder, then switch back to {branch}."
            )
        state["switched"] = now
        file.write_text(json.dumps(state))
        if texts:
            context("PostToolUse", "\n\n".join(texts))
        return
    current = instructions()
    if mode == "start":
        source = data.get("source")
        if source == "compact":
            state["seen"] = state.get("launch", {})
        else:
            state["launch"] = state["seen"] = dict(current)
            if source == "clear":
                # /clear rereads the memory files but not the appended system prompt.
                state["seen"].pop(str(BASE / "CLAUDE.md"), None)
        file.write_text(json.dumps(state))
        return
    seen = state.get("seen", {})
    changed = [f for f, digest in current.items() if seen.get(f) != digest]
    if not changed:
        if failed:
            file.write_text(json.dumps(state))
            context("UserPromptSubmit", failed)
        return
    state["seen"] = current
    state.setdefault("launch", {})
    file.write_text(json.dumps(state))
    text = "The user's standing instructions changed after this session loaded them."
    cloud = str(BASE / "CLAUDE.md")
    others = [f for f in changed if f != cloud]
    if others:
        text += " Read these now and follow them: " + ", ".join(others) + "."
    if cloud in changed:
        text += " Current server instructions:\n\n" + Path(cloud).read_text()
    context("UserPromptSubmit", text + (f"\n\n{failed}" if failed else ""))


if __name__ == "__main__":
    run(sys.argv[1], json.load(sys.stdin))
