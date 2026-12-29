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
