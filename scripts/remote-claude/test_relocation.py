import json
import tempfile
import unittest
from pathlib import Path
from relocation import resolve


class Relocation(unittest.TestCase):
    def test_alias(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            alias = base / "alias"
            alias.write_text("cc-old")
            state = base / "cc-old"
            state.mkdir()
            root = base / "repo"
            (state / "active").write_text(str(root))
            (state / "git.json").write_text(
                json.dumps(dict(host="host", branch="main", local="repo"))
            )

            def check(branch="main", host="host", url="repo"):
                return resolve(
                    base, alias, root, "refs/heads/" + branch, host, lambda *args: url
                )

            self.assertEqual(check(), "cc-old")
            for args in [dict(host="other"), dict(branch="dev"), dict(url="other")]:
                with self.assertRaises(RuntimeError):
                    check(**args)
            alias.write_text("../elsewhere")
            with self.assertRaises(RuntimeError):
                check()


if __name__ == "__main__":
    unittest.main()
