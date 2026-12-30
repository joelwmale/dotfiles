import tempfile
import unittest
from pathlib import Path

from bridge import allowed
from policy import local_only


class Policy(unittest.TestCase):
    def test_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            child = root / "app"
            child.mkdir()
            self.assertFalse(local_only(child))
            file = root / ".dev.yml"
            for data in [
                "local_only: true",
                "local_only: typo",
                "",
                "---\n# local\nlocal_only: true",
            ]:
                file.write_text(data)
                self.assertTrue(local_only(child))
            file.write_text("local_only: false # explicit")
            self.assertFalse(local_only(child))
            self.assertFalse(allowed(".dev.yml"))

    def test_parent_allowlist(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            checkout = root / "demo-web"
            (checkout / ".git").mkdir(parents=True)
            (root / ".dev.yml").write_text("projects:\n  - demo-web\n")
            self.assertTrue(local_only(root))
            self.assertTrue(local_only(root / "demo-app"))
            self.assertTrue(local_only(root / "wt" / "demo-web"))
            self.assertFalse(local_only(checkout / "app"))
            (checkout / ".dev.yml").write_text("local_only: true")
            self.assertTrue(local_only(checkout))
            (checkout / ".dev.yml").unlink()
            (root / ".dev.yml").write_text("projects:\n - demo-web\n - ../invalid")
            self.assertTrue(local_only(checkout))


class Coverage(unittest.TestCase):
    def test_only_root_report_is_ignored(self):
        from bridge import files, reconcile

        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder).resolve()
            local, mirror = state / "local", state / "mirror"
            mirror.mkdir()
            source = [
                "app/Actions/Coverage/Record.php",
                "resources/js/components/coverage/my.tsx",
            ]
            for name in source + [
                "coverage/index.html",
                "app/Coverage/.env",
                "app/Coverage/test.sqlite",
            ]:
                path = local / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("sample")
            self.assertCountEqual(files(local), source)
            self.assertFalse(reconcile(local, mirror, state))
            self.assertCountEqual(files(mirror), source)
            (mirror / source[0]).write_text("remote")
            self.assertFalse(reconcile(local, mirror, state))
            self.assertEqual((local / source[0]).read_text(), "remote")


if __name__ == "__main__":
    unittest.main()
