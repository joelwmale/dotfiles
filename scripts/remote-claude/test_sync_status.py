import json
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import sync_status

NAME = "cc-app-1"
CARD = dict(
    key=NAME, repo="me/app", pending=2, agents=[dict(state="Working")],
    preview=dict(url="https://app.example.dev", state="Ready"),
    pr=dict(number=7, checks="Failed"),
)


class Status(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / NAME).mkdir()
        (self.base / NAME / "active").write_text("/Code/app")
        self.board(time.time())

    def board(self, when):
        data = json.dumps(dict(time=when, cards=[CARD]))
        (self.base / "board.json").write_text(data)
        (self.base / "board/public").mkdir(parents=True, exist_ok=True)
        (self.base / "board/public/state.json").write_text(data)

    def plain(self, parts):
        return re.sub(r"\033\[\d+m|\033]8;;[^\033]*\033\\", "", " | ".join(parts))

    def mac(self, cwd="/Code/app/sub"):
        return self.plain(sync_status.on_mac(self.base, dict(cwd=cwd), time.time())[2])

    def test_mac(self):
        self.assertEqual(
            self.mac(),
            "Preview | PR #7 failed | Mac synced | Claude also on server",
        )
        self.assertEqual(self.mac("/Code/app-other"), "")
        self.board(time.time() - 999)
        self.assertIn("can't reach server", self.mac())

    def test_problems_are_this_project_only_and_plain(self):
        (self.base / "git-error").write_text(
            f"cc-app-12 History diverged\n{NAME} Waiting for matching source files for x"
        )
        self.assertIn("Mac synced", self.mac())
        (self.base / "git-error").write_text(f"{NAME} History diverged. Review refs/x")
        self.assertIn("not in sync: both sides have different commits", self.mac())
        self.assertEqual(list(sync_status.report(self.base)["problems"]), [NAME])

    def test_server(self):
        def show(when, problems):
            (self.base / "mac.json").write_text(
                json.dumps(dict(time=when, problems=problems))
            )
            cwd = f"{self.base}/work/{NAME}"
            return self.plain(sync_status.on_server(self.base, dict(cwd=cwd), time.time())[2])

        now = time.time()
        self.assertTrue(show(now, {}).endswith("| Server synced"))
        self.assertIn("Server, Mac offline 2h", show(now - 7300, {}))
        self.assertIn("not in sync: moved", show(now, {NAME: "moved"}))

    def test_held_back_files_are_counted(self):
        (self.base / NAME / "blocked.json").write_text(json.dumps({"tests/KeyTest.php": []}))
        self.assertIn("| 1 held back", self.mac())

    def test_follows_the_agent_to_its_new_folder(self):
        other = self.base / "cc-app-new-2"
        other.mkdir()
        (other / "active").write_text("/Code/app-new")
        card = dict(key=other.name, project="New app", branch="feat/pix-796-new-task",
                    preview=dict(url="https://new.example.dev", state="Ready"))
        (self.base / "board.json").write_text(
            json.dumps(dict(time=time.time(), cards=[CARD, card]))
        )
        log = self.base / "chat.jsonl"

        def use(tool, **asked):
            row = dict(message=dict(content=[dict(type="tool_use", name=tool, input=asked)]))
            with log.open("a") as f:
                f.write(json.dumps(row) + "\n")

        def show():
            asked = dict(cwd="/Code/app", transcript_path=str(log), session_id="a" * 36)
            name, root, parts = sync_status.on_mac(self.base, asked, time.time())
            return " | ".join([name, root, *parts])

        use("Read", file_path="/Code/app-new/a.php")
        self.assertIn("https://app.example.dev", show())
        use("Bash", command="cd /Code/app-new && ls")
        self.assertIn("https://new.example.dev", show())
        self.assertIn("New app | /Code/app-new | ", show())
        self.assertNotIn("https://app.example.dev", show())
        use("Edit", file_path="/Code/app/a.php")
        self.assertIn("https://app.example.dev", show())
        use("Bash", command='D=/Code/app-new; S=/tmp; cd "$D" && ls')
        self.assertIn("https://new.example.dev", show())
        use("Edit", file_path="/elsewhere/b.php")
        self.assertIn("https://new.example.dev", show())
        with patch.object(sync_status, "CODE", self.base):
            (self.base / "unsynced/.git").mkdir(parents=True)
            use("Edit", file_path=f"{self.base}/unsynced/src/c.php")
            self.assertEqual(show(), f"unsynced | {self.base}/unsynced")
        use("Bash", command="cd /Code/app-new")
        self.assertIn("https://new.example.dev", show())
        with log.open("a") as f:
            f.write('{"message": {"content": [{"type": "tool_use"')
        self.assertIn("https://new.example.dev", show())
        log.write_text("")
        use("Edit", file_path="/Code/app/a.php")
        self.assertNotIn("New app", show())


if __name__ == "__main__":
    unittest.main()
