import json
import re
import tempfile
import time
import unittest
from pathlib import Path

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
        return self.plain(sync_status.on_mac(self.base, dict(cwd=cwd), time.time()))

    def test_mac(self):
        self.assertEqual(
            self.mac(),
            "Mac | in sync with server | Claude is also working on the server | "
            "Preview | PR #7 checks failed | 2 not pushed",
        )
        self.assertEqual(self.mac("/Code/app-other"), "")
        self.board(time.time() - 999)
        self.assertIn("server unreachable", self.mac())

    def test_problems_are_this_project_only_and_plain(self):
        (self.base / "git-error").write_text(
            f"cc-app-12 History diverged\n{NAME} Waiting for matching source files for x"
        )
        self.assertIn("in sync with server", self.mac())
        (self.base / "git-error").write_text(f"{NAME} History diverged. Review refs/x")
        self.assertIn("not in sync: both sides have different commits", self.mac())
        self.assertEqual(list(sync_status.report(self.base)["problems"]), [NAME])

    def test_server(self):
        def show(when, problems):
            (self.base / "mac.json").write_text(
                json.dumps(dict(time=when, problems=problems))
            )
            cwd = f"{self.base}/work/{NAME}"
            return self.plain(sync_status.on_server(self.base, dict(cwd=cwd), time.time()))

        now = time.time()
        self.assertTrue(show(now, {}).startswith("Server | in sync with Mac | Preview"))
        self.assertIn("Mac offline 2h, will catch up", show(now - 7300, {}))
        self.assertIn("not in sync: moved", show(now, {NAME: "moved"}))

    def test_held_back_file_is_named(self):
        blocked = self.base / NAME / "blocked.json"
        blocked.write_text(json.dumps({"tests/KeyTest.php": []}))
        self.assertIn("| KeyTest.php held back by password scan |", self.mac())
        blocked.write_text(json.dumps({"tests/KeyTest.php": [], "z.php": []}))
        self.assertIn("KeyTest.php and 1 more held back", self.mac())

    def test_follows_the_agent_to_its_new_folder(self):
        other = self.base / "cc-app-new-2"
        other.mkdir()
        (other / "active").write_text("/Code/app-new")
        card = dict(key=other.name, project="App", branch="new-task",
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
            return " | ".join(sync_status.on_mac(self.base, asked, time.time()))

        use("Read", file_path="/Code/app-new/a.php")
        self.assertIn("https://app.example.dev", show())
        use("Bash", command="cd /Code/app-new && ls")
        self.assertIn("https://new.example.dev", show())
        self.assertIn("working in App new-task", show())
        self.assertNotIn("https://app.example.dev", show())
        use("Edit", file_path="/Code/app/a.php")
        self.assertIn("https://app.example.dev", show())
        use("Bash", command='D=/Code/app-new; S=/tmp; cd "$D" && ls')
        self.assertIn("https://new.example.dev", show())
        use("Edit", file_path="/elsewhere/b.php")
        self.assertIn("https://new.example.dev", show())
        with log.open("a") as f:
            f.write('{"message": {"content": [{"type": "tool_use"')
        self.assertIn("https://new.example.dev", show())
        log.write_text("")
        use("Edit", file_path="/Code/app/a.php")
        self.assertNotIn("working in", show())


if __name__ == "__main__":
    unittest.main()
