"""Run claude and claude-local for real between a pretend Mac and a pretend server."""

import json
import os
import pty
import select
import shutil
import subprocess as sp
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOST = "dev@server.invalid"

SSH = """#!{python}
import os, sys
args = sys.argv[1:]
rest = []
while args:
    a = args.pop(0)
    if a == "-o": args.pop(0)
    elif a not in ("-tt", "{host}"): rest.append(a)
os.environ.update(HOME="{server}", PATH="{server}/bin:" + os.environ["PATH"])
os.chdir("{server}")
os.execv("/bin/sh", ["sh", "-c", " ".join(rest)])
"""
MUTAGEN = """#!{python}
import json, subprocess, sys
sys.path.insert(0, "{code}")
from bridge import RULES
from pathlib import Path
base = Path("{mac}/Library/Application Support/remote-claude")
if sys.argv[2] == "list":
    print(json.dumps([dict(name=p.parent.name, mode="two-way-safe",
        alpha=dict(path=str(p.parent / "source"), connected=True),
        beta=dict(path=".local/share/cloud-code/work/" + p.parent.name, user="dev",
            host="server.invalid", connected=True),
        symlink=dict(mode="ignore"), ignore=dict(paths=RULES))
        for p in base.glob("cc-*/active")]))
else:
    a = str(base / sys.argv[3] / "source") + "/"
    b = "{server}/.local/share/cloud-code/work/" + sys.argv[3] + "/"
    for x, y in ((a, b), (b, a)):
        subprocess.run(["rsync", "-au", "--exclude", ".git", x, y], check=True)
"""
SESSION = """#!/bin/sh
f="$HOME/state-$1"
case "$2" in
  state) cat "$f" 2>/dev/null || echo None ;;
  stop) rm -f "$f"; echo "stopped $1" >> "$HOME/log" ;;
  resume) [ -e "$f" ] || exit 42; echo "ATTACHED" ;;
  start) shift 3; echo "STARTED $*" ;;
esac
"""


class Commands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        top = Path(tmp.name).resolve()
        self.mac, self.server = top / "mac", top / "srv"
        code = top / "code"
        shutil.copytree(HERE, code, ignore=shutil.ignore_patterns("host.local", "test_*"))
        (code / "host.local").write_text(HOST)
        self.cloud = code / "cloud"
        self.bin = top / "bin"
        self.root = self.mac / "Code/app"
        for d in (self.bin, self.server / "bin", self.root):
            d.mkdir(parents=True)
        values = dict(
            python=sys.executable, host=HOST, server=self.server, mac=self.mac, code=code
        )
        self.tool(self.bin / "ssh", SSH.format(**values))
        self.tool(self.bin / "mutagen", MUTAGEN.format(**values))
        self.tool(self.bin / "claude", '#!/bin/sh\necho "NATIVE $1 $2 $3"\n')
        self.tool(self.server / "bin/cloud-session", SESSION)
        for name, source in (("cloud-git", "cloud-git"), ("cloud-history", "history_copy.py")):
            self.tool(
                self.server / "bin" / name,
                f'#!/bin/sh\nexec {sys.executable} -B {code}/{source} "$@"\n',
            )
        self.git(self.root, "init", "-q", "-b", "master")
        self.configure(self.root)
        (self.root / "a").write_text("base")
        self.commit("base")
        self.git(self.root, "remote", "add", "origin", "git@github.com:example/app.git")
        self.name = name = self.locate()
        base = self.server / ".local/share/cloud-code"
        self.work = base / "work" / name
        self.work.parent.mkdir(parents=True)
        (base / (name + ".ready")).touch()
        self.git(top, "clone", "-q", self.root, self.work)
        self.configure(self.work)
        url = "https://github.com/example/app.git"
        self.git(self.work, "remote", "set-url", "origin", url)
        self.state = self.mac / "Library/Application Support/remote-claude" / name
        (self.state / "source").mkdir(parents=True)
        shutil.copy2(self.root / "a", self.state / "source/a")
        (self.state / "active").write_text(str(self.root))
        (self.state / "history-v1").write_text("0")
        (self.state / "git.json").write_text(json.dumps(dict(
            origin=url, local="git@github.com:example/app.git", branch="master", host=HOST
        )))
        self.clock = 0

    def locate(self):
        return sp.check_output(
            [sys.executable, "-B", "-c", LOCATE, str(self.cloud)],
            cwd=self.root, env=self.env(), text=True,
        ).strip()

    def tool(self, path, text):
        path.write_text(text)
        path.chmod(0o700)

    def env(self):
        keep = {k: v for k, v in os.environ.items() if k != "TERM_PROGRAM"}
        return {**keep, "HOME": str(self.mac), "PATH": f"{self.bin}:{os.environ['PATH']}",
                "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_ALLOW_PROTOCOL": "file:ssh"}

    def git(self, root, *args):
        return sp.check_output(["git", "-C", root, *args], text=True).strip()

    def configure(self, root):
        for k, v in {"user.name": "T", "user.email": "t@example.invalid",
                     "commit.gpgsign": "false", "core.hooksPath": "/dev/null"}.items():
            self.git(root, "config", k, v)

    def commit(self, text):
        self.git(self.root, "add", ".")
        self.git(self.root, "commit", "-qm", text)

    def say(self, home, root, sid, *texts):
        import history_copy

        path = home / ".claude/projects" / history_copy.key(root) / (sid + ".jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            for text in texts:
                self.clock += 1
                f.write(json.dumps(dict(
                    type="user", uuid=str(uuid.uuid4()), sessionId=sid, cwd=str(root),
                    timestamp=f"2026-12-30T01:{self.clock:02}:00.000Z",
                    message=dict(role="user", content=text))) + "\n")
        return path

    def run_cloud(self, mode, *answers):
        pid, fd = pty.fork()
        if not pid:
            os.chdir(self.root)
            os.execve(self.cloud, [str(self.cloud), mode], self.env())
        out, answers, end = b"", list(answers), time.time() + 30
        while time.time() < end:
            if not select.select([fd], [], [], 1)[0]:
                continue
            try:
                data = os.read(fd, 9999)
            except OSError:
                break
            if not data:
                break
            out += data
            if data.endswith((b"/n] ", b"/N] ")):
                self.assertTrue(answers, "Unexpected question: " + out.decode())
                os.write(fd, answers.pop(0).encode() + b"\n")
        os.close(fd)
        os.waitpid(pid, 0)
        self.assertEqual(answers, [], out.decode())
        return out.decode()

    def running(self, state):
        (self.server / ("state-" + self.name)).write_text(state)

    def stopped(self):
        return (self.server / "log").exists()

    def test_there_and_back(self):
        sid = str(uuid.uuid4())
        path = self.say(self.server, self.work, sid, "build it")
        self.running("Running")
        out = self.run_cloud("local", "y")
        self.assertRegex(out, r"NATIVE --resume [0-9a-f-]{36} --chrome")
        self.assertTrue(self.stopped())
        copy = out.split("--resume ")[1].split()[0]
        self.say(self.mac, self.root, copy, "try voiceover")
        (self.root / "a").write_text("fixed on mac")
        self.commit("mac fix")
        out = self.run_cloud("attach", "y")
        self.assertIn("STARTED --resume " + sid, out)
        self.assertIn("try voiceover", path.read_text())
        self.assertEqual((self.work / "a").read_text(), "fixed on mac")
        self.assertEqual(
            self.git(self.work, "rev-parse", "HEAD"), self.git(self.root, "rev-parse", "HEAD")
        )
        self.assertEqual(self.git(self.work, "status", "--porcelain"), "")

    def test_renamed_project(self):
        self.git(self.root, "config", "cloud.project", "new-name")
        self.assertEqual(self.locate(), self.name.replace("cc-app-", "cc-new-name-"))

    def test_busy_server_is_left_alone(self):
        sid = str(uuid.uuid4())
        path = self.say(self.server, self.work, sid, "long job")
        self.running("Working")
        out = self.run_cloud("local", "y", "")
        self.assertIn("Left it running", out)
        self.assertNotIn("NATIVE", out)
        self.say(self.mac, self.root, str(uuid.uuid4()), "newer on the mac")
        before = path.read_text()
        self.assertIn("ATTACHED", self.run_cloud("attach"))
        self.assertEqual(path.read_text(), before)
        self.assertFalse(self.stopped())

    def test_mismatch_does_not_open_by_itself(self):
        self.say(self.server, self.work, str(uuid.uuid4()), "work")
        self.git(self.work, "commit", "-q", "--allow-empty", "-m", "server")
        (self.root / "a").write_text("mac")
        self.commit("mac")
        out = self.run_cloud("local", "y", "")
        self.assertIn("do not match", out)
        self.assertNotIn("NATIVE", out)


LOCATE = """
import sys
from pathlib import Path
path = Path(sys.argv[1])
sys.path.insert(0, str(path.parent))
text = path.read_text()
space = {"__name__": "cloud", "__file__": str(path)}
exec(compile(text[: text.index("\\ndef run(")], str(path), "exec"), space)
print(space["locate"](Path.cwd().resolve())[1])
"""

if __name__ == "__main__":
    unittest.main()
