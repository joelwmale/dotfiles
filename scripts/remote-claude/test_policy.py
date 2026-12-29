import tempfile, unittest
from pathlib import Path
from policy import local_only
from bridge import allowed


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
