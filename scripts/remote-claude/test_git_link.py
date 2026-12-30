import tempfile
import unittest
from pathlib import Path

from git_link import advance, git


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


if __name__ == "__main__":
    unittest.main()
