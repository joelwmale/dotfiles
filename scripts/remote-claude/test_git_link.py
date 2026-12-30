import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path

from git_link import advance, ancestor, git, send


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

        def run(*args):
            return git(self.root, *args)

        self.git = run
        run("init", "-q", "-b", "task")
        for k, v in {
            "user.name": "Test",
            "user.email": "test@example.invalid",
            "commit.gpgsign": "false",
            "core.hooksPath": "/dev/null",
        }.items():
            run("config", k, v)
        self.file = self.root / "tracked"
        self.file.write_text("base")
        run("add", "tracked")
        run("commit", "-qm", "base")
        self.old = run("rev-parse", "HEAD")
        run("switch", "-qc", "incoming")
        self.file.write_text("remote")
        run("commit", "-qam", "incoming")
        self.target = run("rev-parse", "HEAD")
        run("switch", "-q", "task")

    def apply(self):
        advance(self.root, "refs/heads/task", self.target)

    def test_matching_files(self):
        self.file.write_text("remote")
        extra = self.root / "local"
        extra.write_text("unrelated")
        self.apply()
        self.assertEqual(self.git("rev-parse", "HEAD"), self.target)
        self.assertEqual(extra.read_text(), "unrelated")
        self.assertEqual(self.git("diff", "HEAD"), "")
        self.target = self.old
        with self.assertRaisesRegex(RuntimeError, "diverged"):
            self.apply()

    def test_conflict_and_staging(self):
        self.file.write_text("mac")
        with self.assertRaisesRegex(RuntimeError, "matching"):
            self.apply()
        self.assertEqual(self.file.read_text(), "mac")
        self.git("add", "tracked")
        self.file.write_text("remote")
        with self.assertRaisesRegex(RuntimeError, "Staged"):
            self.apply()
        self.assertEqual(self.git("show", ":tracked"), "mac")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.old)


class ToServer(unittest.TestCase):
    """The Mac commits, and only the changed files have reached the server."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name).resolve()
        self.base = home / ".local/share/cloud-code"
        self.name = "cc-app-123456789abc"
        self.server = self.base / "work" / self.name
        self.server.mkdir(parents=True)
        (self.base / (self.name + ".ready")).touch()
        self.mac = home / "mac"
        self.identity(self.server, "init", "-q", "-b", "task")
        self.write(self.server, "a", "base")
        self.write(self.server, "auth.json", "example")
        git(self.server, "add", ".")
        git(self.server, "commit", "-qm", "base")
        git(home, "clone", "-q", self.server, "mac")
        self.identity(self.mac)
        # What the server has is not proof that GitHub has it.
        git(self.mac, "remote", "remove", "origin")
        git(self.server, "rm", "-q", "--cached", "auth.json")
        git(self.server, "read-tree", "HEAD")
        (self.server / "auth.json").unlink()
        git(self.server, "update-index", "--skip-worktree", "auth.json")
        self.old = git(self.mac, "rev-parse", "HEAD")
        here = Path(__file__).resolve().parent
        self.shim = home / "ssh"
        self.shim.write_text(
            f"#!/bin/sh\nshift\nHOME={home} exec {sys.executable} -B {here}/$*\n"
        )
        self.shim.chmod(0o700)

    def identity(self, root, *first):
        if first:
            git(root, *first)
        for k, v in {
            "user.name": "Test",
            "user.email": "test@example.invalid",
            "commit.gpgsign": "false",
            "core.hooksPath": "/dev/null",
        }.items():
            git(root, "config", k, v)

    def write(self, root, name, text):
        (root / name).write_text(text)

    def commit(self, **files):
        for name, text in files.items():
            self.write(self.mac, name, text)
        git(self.mac, "add", ".")
        git(self.mac, "commit", "-qm", "mac")
        return git(self.mac, "rev-parse", "HEAD")

    def send(self, new):
        send(
            self.mac, "task", self.old, new, [str(self.shim), "host"],
            str(self.server), self.name,
        )

    def head(self):
        return git(self.server, "rev-parse", "HEAD")

    def test_server_takes_commits_once_files_match(self):
        new = self.commit(a="changed", b="added")
        with self.assertRaisesRegex(RuntimeError, "matching source files"):
            self.send(new)
        self.assertEqual(self.head(), self.old)
        self.write(self.server, "a", "changed")
        self.write(self.server, "b", "added")
        self.write(self.server, "draft", "unfinished")
        self.send(new)
        self.assertEqual(self.head(), new)
        self.assertEqual(git(self.server, "status", "--porcelain"), "?? draft")

    def test_server_work_is_never_replaced(self):
        new = self.commit(a="changed")
        self.write(self.server, "a", "server edit")
        with self.assertRaisesRegex(RuntimeError, "matching source files"):
            self.send(new)
        self.assertEqual((self.server / "a").read_text(), "server edit")
        git(self.server, "commit", "-qam", "server commit")
        mine = self.head()
        with self.assertRaisesRegex(RuntimeError, "newer commits"):
            self.send(new)
        self.assertEqual(self.head(), mine)
        self.assertFalse(ancestor(self.mac, new, self.old))

    def test_private_commits_stay_on_the_mac(self):
        for files in (
            {".env": "A=1"},
            {"key.txt": "ghp_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5"},
        ):
            with self.subTest(files=list(files)):
                new = self.commit(**files)
                with self.assertRaisesRegex(RuntimeError, "kept off|password or key"):
                    self.send(new)
                missing = sp.run(
                    ["git", "-C", self.server, "cat-file", "-e", new],
                    stderr=sp.DEVNULL,
                )
                self.assertNotEqual(missing.returncode, 0)
                git(self.mac, "reset", "-q", "--hard", self.old)


if __name__ == "__main__":
    unittest.main()
