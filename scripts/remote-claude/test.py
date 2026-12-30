import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from bridge import reconcile


class Check(unittest.TestCase):
    def test_safety(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t).resolve()
            a, b = p / "local", p / "mirror"
            a.mkdir()
            b.mkdir()
            sp.run(["git", "init", "-q", a], check=True)
            (a / ".gitignore").write_text("ignored.txt\n")
            (a / "ok.py").write_text("start")
            (a / "link").symlink_to(a / "ok.py")
            for f in [
                "ignored.txt",
                ".env",
                ".env.production",
                "db.sqlite",
                "db.sql.gz",
                "prod.pem",
                "credentials.json",
                "auth.json",
                "foo.p8",
                "google-services.json",
                ".npmrc",
                "backup.db-wal",
            ]:
                (a / f).write_text("blocked")
            self.assertFalse(reconcile(a, b, p))
            self.assertEqual(
                sorted(x.name for x in b.iterdir()), [".gitignore", "ok.py"]
            )
            (a / "ok.py").write_text("local")
            (b / "ok.py").write_text("remote")
            self.assertTrue(reconcile(a, b, p))
            self.assertEqual((a / "ok.py").read_text(), "local")
            self.assertEqual((b / "ok.py").read_text(), "remote")
            (a / "ok.py").write_text("remote")
            self.assertFalse(reconcile(a, b, p))
            (b / "ok.py").write_text("after")
            self.assertFalse(reconcile(a, b, p))
            self.assertEqual((a / "ok.py").read_text(), "after")
            (a / "password.py").write_text('token = "ghp_' + "AbCd1234z" * 4 + '"')
            self.assertTrue(reconcile(a, b, p))
            self.assertFalse((b / "password.py").exists())
            (a / "password.py").unlink()
            (a / "disguised.data").write_bytes(b"SQLite format 3\x00" + bytes(200))
            self.assertTrue(reconcile(a, b, p))
            self.assertFalse((b / "disguised.data").exists())
            (a / "disguised.data").unlink()
            (a / "new.py").write_text("changed")

            def changed_branch():
                raise RuntimeError("changed checkout")

            with self.assertRaisesRegex(RuntimeError, "changed checkout"):
                reconcile(a, b, p, changed_branch)
            self.assertFalse((b / "new.py").exists())
            (a / "new.py").unlink()
            (b / "ignored.txt").write_text("incoming")
            reconcile(a, b, p)
            self.assertEqual((a / "ignored.txt").read_text(), "blocked")


if __name__ == "__main__":
    unittest.main()
