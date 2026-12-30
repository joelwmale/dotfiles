import io
import json
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import push_config

HERE = Path(__file__).resolve().parent
install = runpy.run_path(str(HERE / "cloud-config"))["install"]


class Config(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.mac = self.root / "mac"
        self.home = self.root / "server"
        (self.home / ".local/share/cloud-code").mkdir(parents=True)
        (self.home / ".claude").mkdir()
        self.remote = self.home / ".claude"
        for name in ("rules/a.md", "agents/b.md", "hooks/c.py", "skills/d/SKILL.md"):
            self.put(name, name)
        self.put("skills/synced/x/SKILL.md", "no")
        self.put("skills/.trash/old/SKILL.md", "no")
        self.put("CLAUDE.md", "main")
        self.put("statusline.sh", "line")
        self.put(
            "settings.json",
            json.dumps(
                {
                    "model": "opus",
                    "statusLine": {"type": "command", "command": "x"},
                    "permissions": {"deny": ["Bash(sudo:*)"], "allow": ["x"]},
                    "hooks": {"PreToolUse": [{"matcher": "Agent", "hooks": []}]},
                }
            ),
        )

    def put(self, name, text):
        path = self.mac / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def push(self):
        def ssh(args, input, **kwargs):
            install(io.BytesIO(input), self.home)
            return type("Result", (), {"returncode": 0})()

        with (
            patch.object(push_config, "scan"),
            patch.object(push_config.sp, "run", ssh),
        ):
            return push_config.push(self.mac, self.root, ["ssh"])

    def test_copies_and_merges(self):
        (self.remote / "settings.json").write_text('{"model": "server-model"}')
        self.assertTrue(self.push())
        self.assertEqual((self.remote / "rules/a.md").read_text(), "rules/a.md")
        self.assertEqual((self.remote / "statusline.sh").read_text(), "line")
        settings = json.loads((self.remote / "settings.json").read_text())
        self.assertEqual(settings["statusLine"]["command"], "x")
        self.assertFalse((self.remote / "skills/synced").exists())
        self.assertFalse((self.remote / "skills/.trash").exists())
        settings = json.loads((self.remote / "settings.json").read_text())
        self.assertEqual(settings["model"], "server-model")
        self.assertEqual(settings["permissions"], {"deny": ["Bash(sudo:*)"]})
        commands = json.dumps(settings["hooks"]["PreToolUse"])
        self.assertIn("Agent", commands)
        self.assertIn("guard.py pre", commands)
        self.assertFalse(self.push())

    def test_removes_only_what_it_installed(self):
        own = self.remote / "skills/mine/SKILL.md"
        own.parent.mkdir(parents=True)
        own.write_text("server")
        self.push()
        (self.mac / "skills/d/SKILL.md").unlink()
        self.push()
        self.assertFalse((self.remote / "skills/d").exists())
        self.assertEqual(own.read_text(), "server")

    def test_never_overwrites_a_server_file(self):
        (self.remote / "rules").mkdir()
        (self.remote / "rules/a.md").write_text("made on the server")
        with self.assertRaises(SystemExit):
            self.push()
        self.assertEqual(
            (self.remote / "rules/a.md").read_text(), "made on the server"
        )
        self.assertFalse((self.remote / "CLAUDE.md").exists())


class Scan(unittest.TestCase):
    def test_secret_stops_the_push(self):
        token = "ghp_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3z" + "Ab"
        with self.assertRaisesRegex(RuntimeError, "rules/x.md"):
            push_config.scan({"rules/x.md": (f"token = {token}".encode(), 0o600)})


if __name__ == "__main__":
    unittest.main()
