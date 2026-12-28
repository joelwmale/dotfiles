"""Receive a narrow set of user-confirmed actions over authenticated SSH."""

import json, os, re, shlex, subprocess as sp, sys, time
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
BASE = Path.home() / "Library/Application Support/remote-claude"
CACHE = BASE / "board.json"
HOST = (
    (HERE / "host.local").read_text().strip() if (HERE / "host.local").exists() else ""
)
SSH = [
    "ssh",
    "-T",
    "-oBatchMode=yes",
    "-oStrictHostKeyChecking=yes",
    "-oConnectTimeout=6",
    "-oServerAliveInterval=5",
    "-oServerAliveCountMax=3",
    HOST,
]
KEY = re.compile(r"cc-[a-z0-9-]{1,64}")


def script(body, *args, timeout=8):
    return sp.check_output(
        ["osascript", "-e", "on run argv\n" + body + "\nend run", *args],
        timeout=timeout,
        text=True,
    ).strip()


def notify(msg):
    try:
        script('display notification (item 1 of argv) with title "Workspaces"', msg)
    except (OSError, sp.SubprocessError):
        pass


def ask(message):
    return (
        script(
            'return button returned of (display dialog (item 1 of argv) with title "Vultr request" buttons {"Decline", "Allow"} default button "Decline" giving up after 35)',
            message,
            timeout=40,
        )
        == "Allow"
    )


def local(key):
    if not KEY.fullmatch(key):
        raise ValueError()
    path = Path((BASE / key / "active").read_text()).resolve(strict=True)
    if (Path.home() / "Code") not in path.parents:
        raise ValueError()
    return path


def handle(req):
    action, key, value = (req[k] for k in ("action", "key", "value"))
    if not all(isinstance(v, str) for v in (action, key, value)) or not KEY.fullmatch(
        key
    ):
        return False
    if action == "pbcopy":
        data = value.encode()
        if (
            not data
            or len(data) > 65536
            or not ask(
                f"Replace your Mac clipboard with {len(data)} bytes of text from {key}?"
            )
        ):
            return False
        sp.run(["/usr/bin/pbcopy"], input=data, check=True, timeout=5)
        return True
    if len(value) > 4096 or re.search(r"[\x00-\x1f\x7f]", value):
        return False
    if action in ("open", "code"):
        root = local(key)
        path = (root / value).resolve(strict=True)
        if (
            not path.is_relative_to(root)
            or not path.is_dir()
            or Path(value).is_absolute()
        ):
            return False
        if not ask(
            f"Open {path} in "
            + ("Finder" if action == "open" else "Visual Studio Code")
            + "?"
        ):
            return False
        args = ["-a", "Visual Studio Code"] if action == "code" else []
        args.append(str(path))
    elif action in ("url", "preview"):
        url = urlsplit(value)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username is not None
            or "\\" in value
            or not value.isascii()
        ):
            return False
        if not ask(
            f"Open HTTPS link from {key} in your browser?\nHost: {url.hostname}\n{value[:300]}"
        ):
            return False
        args = [value]
    else:
        return False
    sp.run(["/usr/bin/open", *args], timeout=6, check=True)
    return True


def events(old, new):
    prev = {c["key"]: c for c in old["cards"]}
    for c in new["cards"]:
        before = prev.get(c["key"])
        if not before:
            continue
        label = c["project"] + " / " + c["branch"]
        event = c.get("event")
        if event and event != before.get("event"):
            yield label + (
                " · Claude needs input"
                if event[1] == "input"
                else " · Claude finished a turn"
            )
        for a in c["agents"]:
            if event and a["name"] == "Claude":
                continue
            prior = next(
                (x["state"] for x in before["agents"] if x["name"] == a["name"]), None
            )
            if a["state"] == "Approval" and prior != "Approval":
                yield label + " · " + a["name"] + " needs input"
            if prior == "Working" and a["state"] == "Running":
                yield label + " · " + a["name"] + " stopped working. Check the result."
        if (c["pr"] or {}).get("checks") == "Failed" and (before["pr"] or {}).get(
            "checks"
        ) != "Failed":
            yield label + " · CI failed"
        if (
            c["preview"]["state"] in ("Check preview", "Build failed")
            and c["preview"]["state"] != before["preview"]["state"]
        ):
            yield label + " · Check preview"
    if new["freeGiB"] < 5 <= old["freeGiB"]:
        yield "Vultr has less than 5 GiB free"


def receive():
    old = json.loads(CACHE.read_text()) if CACHE.exists() else None
    with sp.Popen([*SSH, "cloud-mac listen"], stdin=sp.PIPE, stdout=sp.PIPE) as proc:
        for line in proc.stdout:
            msg = json.loads(line)
            if "snapshot" in msg:
                proc.stdin.write(b"ack\n")
                proc.stdin.flush()
            if "request" in msg:
                try:
                    ok = handle(msg["request"])
                except (OSError, ValueError, KeyError, TypeError, sp.SubprocessError):
                    ok = False
                proc.stdin.write(b"ok\n" if ok else b"no\n")
                proc.stdin.flush()
            elif (new := msg.get("snapshot")) and new != old:
                tmp = CACHE.with_suffix(".tmp")
                tmp.write_text(json.dumps(new))
                tmp.replace(CACHE)
                if old:
                    for note in events(old, new):
                        notify(note)
                old = new


def read():
    if CACHE.exists():
        state = json.loads(CACHE.read_text())
        if time.time() - state["time"] < 90:
            return state
    return json.loads(
        sp.check_output(
            [*SSH, "cat .local/share/cloud-code/board/public/state.json"], timeout=10
        )
    )


def pick():
    command = shlex.join([sys.executable, str(HERE / "companion.py"), "choose"])
    sp.run(["osascript", HERE / "tab.applescript", Path.home(), command], check=True)


def choose(state):
    rows = []
    for c in state["cards"]:
        if not KEY.fullmatch(c["key"]):
            continue
        for a in c["agents"]:
            if a["name"] not in ("Claude", "Codex"):
                continue
            label = "   ·   ".join([c["project"], c["branch"], a["name"], a["state"]])
            rows.append((label, c["key"], a["name"].lower()))
    if not rows:
        notify("No remote sessions detected")
        return
    labels = [
        f"{i + 1}\t" + re.sub(r"[\x00-\x1f\x7f]", " ", r[0]) for i, r in enumerate(rows)
    ]
    result = sp.run(
        [
            "/opt/homebrew/bin/fzf",
            "--no-multi",
            "--no-sort",
            "--delimiter=\t",
            "--with-nth=2..",
            "--prompt=Workspaces › ",
            "--layout=reverse",
            "--border=rounded",
            "--header=Enter to attach · Esc to cancel",
        ],
        text=True,
        input="\n".join(labels),
        stdout=sp.PIPE,
        env={
            **os.environ,
            "FZF_DEFAULT_OPTS": "",
            "FZF_DEFAULT_OPTS_FILE": "/dev/null",
        },
    )
    if result.returncode:
        return
    choice = int(result.stdout.split("\t", 1)[0])
    if not 1 <= choice <= len(rows):
        return
    _, key, agent = rows[choice - 1]
    try:
        folder = local(key)
    except (OSError, ValueError):
        folder = Path.home()
    os.chdir(folder)
    os.execv(HERE / "cloud", ["cloud", "jump", key, agent])


def health(state):
    print(
        f"Vultr · {state['freeGiB']} GiB free · snapshot {int(time.time() - state['time'])}s old"
    )
    for c in state["cards"]:
        if not KEY.fullmatch(c["key"]):
            continue
        flags = []
        blocked = BASE / c["key"] / "blocked.json"
        if blocked.is_file() and (count := len(json.loads(blocked.read_text()))):
            flags.append(f"{count} quarantined")
        if c["pending"]:
            flags.append(f"{c['pending']} commits outside known origin refs")
        if not c["agents"] and c["when"] and time.time() - c["when"] > 14 * 86400:
            flags.append("no agent, last commit over 14 days ago")
        if (BASE / c["key"] / "error").exists():
            flags.append("sync error")
        if c["changes"] and c["changes"]["total"]:
            flags.append("uncommitted edits")
        print(c["key"], ", ".join(flags) or "no flags")
    if (BASE / "git-error").exists():
        print("Git sync needs review")
    sp.run(["mutagen", "sync", "list"])


if __name__ == "__main__":
    os.umask(0o077)
    if not re.fullmatch(r"[\w.-]+@[\w.-]+", HOST):
        sys.exit("Invalid SSH destination")
    try:
        if sys.argv[1] == "watch":
            receive()
        elif sys.argv[1] == "pick":
            pick()
        elif sys.argv[1] == "choose":
            choose(read())
        elif sys.argv[1] == "health":
            health(read())
    except (OSError, ValueError, sp.SubprocessError):
        sys.exit("Workspace service unavailable")
