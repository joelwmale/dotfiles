import json
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

import preview_db


class Database(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def phpunit(self, value):
        (self.root / "phpunit.xml").write_text(
            f'<phpunit><php><env name="DB_CONNECTION" value="{value}"/></php></phpunit>'
        )

    def test_follows_the_test_connection(self):
        self.assertFalse(preview_db.tests_on_mysql(self.root))
        self.phpunit("sqlite")
        self.assertFalse(preview_db.tests_on_mysql(self.root))
        self.phpunit("mysql")
        self.assertTrue(preview_db.tests_on_mysql(self.root))

    def test_schema_keeps_existing_names(self):
        name = "cc-rethread-a72802f0b05e"
        self.assertEqual(
            preview_db.schema("rethread", name), "rethread_preview_a72802f0b05e"
        )
        self.assertEqual(
            preview_db.schema("kindycloud-web", name),
            "kindycloud_web_preview_a72802f0b05e",
        )
        self.assertTrue(preview_db.create("x`; DROP", "me"))

    def test_switch_keeps_the_key(self):
        env = "# m\nAPP_KEY=abc\nDB_CONNECTION=sqlite\nDB_DATABASE=/x\nLOG=1\n"
        out = preview_db.to_mysql(env, "app_preview_1", "me")
        self.assertIn("APP_KEY=abc\nLOG=1\n", out)
        self.assertIn("DB_DATABASE=app_preview_1", out)
        self.assertNotIn("sqlite", out)

    def test_problem_quotes_the_error(self):
        sp.run(["git", "init", "-q", self.root], check=True)
        log = self.root / "log"
        log.write_text("fine\n\x1b[31mRuntimeException\x1b[0m\nno fulltext error\n")
        file = self.root / "x.problem"
        preview_db.record_problem(file, self.root, "php failed", log)
        data = json.loads(file.read_text())
        self.assertEqual(data["lines"], ["RuntimeException", "no fulltext error"])
        self.assertEqual(data["common"], str(self.root / ".git"))


if __name__ == "__main__":
    unittest.main()
