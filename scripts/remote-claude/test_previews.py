import unittest

from preview_names import label, select, suggest


class Names(unittest.TestCase):
    def test_normalise(self):
        self.assertEqual(suggest("sample", "master", True, "sample"), "sample")
        self.assertEqual(
            suggest("sample", "fix/ret-617-thing", False, "different"), "ret617"
        )
        self.assertEqual(suggest("sample", "RET-638-fix", False, "different"), "ret638")
        self.assertEqual(suggest("sample", "", False, "sample-ret-651"), "ret651")
        self.assertEqual(
            suggest("sample", "features/new cart", False, "different"),
            "sample-features-new-cart",
        )
        self.assertEqual(
            suggest("sample", "feat/ret-568-x", False, "sample-ret-567"), "ret568"
        )
        self.assertLessEqual(len(label("a" * 256)), 50)

    def test_never_guess_duplicate(self):
        rows = [("one", "fix/ret-518", "ret518"), ("two", "feat/ret-518", "ret518")]
        with self.assertRaises(ValueError):
            select(rows, "ret518")
        self.assertEqual(select(rows, "one"), rows[0])
        with self.assertRaises(ValueError):
            select(rows, "unknown")

    def test_managed_clone_uses_project_name_not_folder(self):
        import subprocess
        import tempfile
        from pathlib import Path

        from preview_names import worktrees

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "cc-demo-web-0123456789ab"
            linked = root.parent / "cc-demo-web-feat-cart-0123456789ab"

            def git(*args):
                subprocess.run(["git", "-C", root, *args], check=True)

            root.mkdir()
            git("init", "-q", "-b", "master")
            identity = ("-c", "user.name=t", "-c", "user.email=t@example.test")
            git(*identity, "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "x")
            git("worktree", "add", "-q", "-b", "feat/new-cart", str(linked))
            self.assertEqual(worktrees(linked)[1][1][2], "cc-demo-web-0123456789ab-feat-new-cart")

            git("config", "--local", "cloud.project", "demo-web")
            project, trees = worktrees(linked)
            self.assertEqual(project, "demo-web")
            self.assertEqual([t[2] for t in trees], ["demo-web", "demo-web-feat-new-cart"])




class PullRequests(unittest.TestCase):
    def test_invalid_number_and_fork_rejected_before_fetch(self):
        from pathlib import Path
        from unittest.mock import patch

        from preview_names import pr_worktree

        with patch("preview_names.sp.check_output") as run:
            with self.assertRaises(SystemExit):
                pr_worktree("--help", Path("/base"), Path("/home"))
            run.assert_not_called()
            run.side_effect = [
                "/base/work/demo/.git",
                "demo",
                "https://github.com/org/demo.git",
                '{"state":"OPEN","isCrossRepository":true,"headRefOid":"abc"}',
            ]
            with self.assertRaisesRegex(SystemExit, "same-repository"):
                pr_worktree("7", Path("/base"), Path("/home"))
            self.assertEqual(run.call_count, 4)

    def test_pr_is_detached_reused_and_never_resets_edits(self):
        import json
        import subprocess
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from preview_names import pr_worktree

        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            base = home / "base"
            repo = base / "work/demo"
            repo.mkdir(parents=True)
            run = subprocess.check_output

            def git(*args):
                return run(["git", "-C", repo, *args], text=True).strip()

            git("init", "-q", "-b", "main")
            git("config", "cloud.project", "demo")
            git("remote", "add", "origin", "https://github.com/org/demo.git")
            (repo / "page").write_text("original")
            git("add", "page")
            git(
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "-qm",
                "initial",
            )
            sha = git("rev-parse", "HEAD")
            (repo / "page").write_text("in progress")

            def output(args, **kwargs):
                if args[0] == "gh":
                    return json.dumps(
                        {"state": "OPEN", "isCrossRepository": False, "headRefOid": sha}
                    )
                if args[1] == "fetch":
                    return git("update-ref", args[-1].split(":")[1], sha)
                return run(args, cwd=repo, **kwargs)

            with patch("preview_names.sp.check_output", side_effect=output):
                result = pr_worktree("7", base, home)
                dest, _, _, hint = result
                self.assertEqual(hint, "demo-pr-7")
                self.assertEqual((dest / "page").read_text(), "original")
                self.assertEqual(pr_worktree("7", base, home), result)
                (dest / "page").write_text("edited")
                with self.assertRaisesRegex(SystemExit, "modified"):
                    pr_worktree("7", base, home)
                self.assertEqual((dest / "page").read_text(), "edited")
                self.assertEqual((repo / "page").read_text(), "in progress")


if __name__ == "__main__":
    unittest.main()
