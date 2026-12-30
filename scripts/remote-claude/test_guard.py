import io
import json
import os
import subprocess as sp
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import guard


class Guard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        guard.configure(self.home)
        self.root = guard.WORK / "cc-app-1"
        self.make(self.root)
        (guard.BASE / "cc-app-1.branch").write_text("master")
        self.outside = self.home / "elsewhere"
        self.make(self.outside)

    def git(self, root, *args):
        return sp.check_output(["git", "-C", root, *args], text=True).strip()

    def make(self, root):
        root.mkdir(parents=True)
        self.git(root, "init", "-q", "-b", "master")
        for k, v in {
            "user.name": "Test",
            "user.email": "test@example.invalid",
            "commit.gpgsign": "false",
            "core.hooksPath": "/dev/null",
        }.items():
            self.git(root, "config", k, v)
        (root / "file").write_text("x")
        self.git(root, "add", ".")
        self.git(root, "commit", "-qm", "base")
        self.git(root, "branch", "other")

    def refused(self, command, cwd=None):
        return guard.refusal(command, cwd or self.root) is not None

    def test_blocks_leaving_the_branch(self):
        for command in (
            "git checkout other",
            "git checkout -b hotfix/x",
            "git switch other",
            "git switch -c new",
            "git checkout --detach",
            "git checkout HEAD~0",
            "git checkout -",
            "gh pr checkout 7",
            "git fetch origin master 2>&1 | tail -1; git checkout -b hotfix/x",
            "FOO=1 git -c a.b=c checkout other",
            f"cd /tmp && git -C {self.root} switch other",
            f"cd {self.root}\ngit checkout other",
            "if true; then git checkout other; fi",
            "git branch -m renamed",
        ):
            self.assertTrue(self.refused(command), command)

    def test_allows_everything_else(self):
        for command in (
            "git checkout master",
            "git switch master",
            "git checkout -- file",
            "git checkout file",
            "git checkout other -- file",
            "git checkout other file",
            "git status",
            "git branch -d other",
            "echo git checkout other",
            'git commit -m "stop git checkout other"',
            f"cd {self.outside} && git checkout other",
            f"git -C {self.outside} checkout -b new",
            f"(cd {self.outside} && ls); git status",
            "cloud-git start new master",
            "cat 'unclosed",
        ):
            self.assertFalse(self.refused(command), command)
        self.assertFalse(self.refused("git checkout other", self.outside))

    def test_subshell_cd_does_not_leak(self):
        self.assertTrue(
            self.refused(f"(cd {self.outside} && ls); git checkout other")
        )

    def hook(self, mode, **data):
        out = io.StringIO()
        with redirect_stdout(out):
            guard.run(mode, {"session_id": "s1", "cwd": str(self.root), **data})
        return out.getvalue()

    def test_pre_hook_denies(self):
        out = json.loads(
            self.hook("pre", tool_input={"command": "git checkout other"})
        )["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertEqual(self.hook("pre", tool_input={"command": "git status"}), "")

    def test_reports_a_switch_it_could_not_prevent_once(self):
        self.assertEqual(self.hook("post"), "")
        self.git(self.root, "switch", "-q", "other")
        self.assertIn("other", self.hook("post"))
        self.assertEqual(self.hook("post"), "")

    def test_rebase_in_progress_is_not_a_switch(self):
        self.git(self.root, "checkout", "-q", "--detach")
        (self.root / ".git/rebase-merge").mkdir()
        self.assertEqual(self.hook("post"), "")

    def test_running_session_hears_about_changed_instructions_once(self):
        rules = self.home / ".claude/rules"
        rules.mkdir(parents=True)
        (rules / "a.md").write_text("one")
        cloud = guard.BASE / "CLAUDE.md"
        cloud.write_text("cloud one")
        self.hook("start", source="startup")
        self.assertEqual(self.hook("prompt"), "")
        (rules / "a.md").write_text("two")
        cloud.write_text("cloud two")
        text = self.hook("prompt")
        self.assertIn("a.md", text)
        self.assertIn("cloud two", text)
        self.assertEqual(self.hook("prompt"), "")

    def test_session_older_than_the_hook_gets_everything(self):
        (guard.BASE / "CLAUDE.md").write_text("cloud one")
        self.assertIn("cloud one", self.hook("prompt"))

    def test_reports_setup_failure_once_and_only_for_this_project(self):
        folder = guard.BASE / "previews"
        folder.mkdir()
        data = dict(root="/new", message="php failed", lines=["boom"], common="/other")
        (folder / "a.problem").write_text(json.dumps(data))
        self.assertEqual(self.hook("post"), "")
        data["common"] = str(self.root / ".git")
        (folder / "b.problem").write_text(json.dumps(data))
        self.assertIn("boom", self.hook("post"))
        self.assertEqual(self.hook("post"), "")
        self.assertEqual(self.hook("prompt"), "")

    def test_compaction_repeats_what_changed_since_launch(self):
        cloud = guard.BASE / "CLAUDE.md"
        cloud.write_text("one")
        self.hook("start", source="startup")
        cloud.write_text("two")
        self.assertIn("two", self.hook("prompt"))
        self.hook("start", source="compact")
        self.assertIn("two", self.hook("prompt"))


if __name__ == "__main__":
    unittest.main()
