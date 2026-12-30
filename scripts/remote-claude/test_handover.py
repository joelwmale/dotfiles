import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import chats
import handover
import history_copy
from history_return import convert

NAME = "cc-app-123456789abc"


class Handover(unittest.TestCase):
    """One conversation, copied between two pretend home folders."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name).resolve()
        self.mac, self.server = self.top / "mac", self.top / "home/dev"
        self.root = self.mac / "Code/app"
        self.work = self.server / ".local/share/cloud-code/work"
        self.clock = 0

    def at(self, home):
        return patch.dict(os.environ, HOME=str(home))

    def say(self, home, root, sid, *texts, **extra):
        with self.at(home):
            path = chats.folder(root) / (sid + ".jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            for text in texts:
                self.clock += 1
                role = "assistant" if text.startswith("Claude:") else "user"
                row = dict(
                    type=role, uuid=str(uuid.uuid4()), sessionId=sid, cwd=str(root),
                    timestamp=f"2026-12-30T01:{self.clock:02}:00.000Z",
                    message=dict(role=role, content=text), **extra,
                )
                f.write(json.dumps(row) + "\n")
        return path

    def both(self):
        with self.at(self.mac):
            mac = next(iter(chats.newest(self.root)), None)
            known = chats.read(mac["path"])[1] if mac else []
        with self.at(self.server):
            server = [
                dict(c, workspace=NAME)
                for c in chats.newest(self.work / NAME, frozenset(known))
            ]
        twin = next((c for c in server if c["common"]), None)
        if twin:
            mac = chats.read(mac["path"], handover.theirs(mac["path"], twin["common"]))[0]
        return handover.compare(mac, server)

    def bring(self, path):
        sid = str(uuid.uuid4())
        with self.at(self.mac):
            out = chats.folder(self.root) / (sid + ".jsonl")
        out.parent.mkdir(parents=True, exist_ok=True)
        rows = convert(path.read_text().splitlines(), sid, self.root, {NAME: str(self.root)})
        out.write_text("".join(r + "\n" for r in rows))
        return sid

    def back(self, mac, twin):
        found = handover.turns(mac["path"], {NAME: str(self.root)}, twin and twin["common"])
        payload = dict(turns=found)
        if twin:
            payload.update(workspace=twin["workspace"], id=twin["id"])
        with self.at(self.server):
            return history_copy.extend(self.work, NAME, payload), found

    def test_round_trip_keeps_one_conversation(self):
        sid = str(uuid.uuid4())
        path = self.say(self.server, self.work / NAME, sid, "start", "Claude: done")
        self.assertEqual(self.both()[0], "server")
        copy = self.bring(path)
        self.assertEqual(self.both()[0], "same")
        self.say(self.mac, self.root, copy, "try voiceover", f"Claude: edited {self.root}/a.php")
        side, mac, twin = self.both()
        self.assertEqual((side, twin["id"]), ("mac", sid))
        before = path.read_text()
        result, found = self.back(mac, twin)
        self.assertEqual(result, sid)
        self.assertEqual(len(found), 2)
        self.assertIn(f"work/{NAME}/a.php", found[1][3])
        self.assertTrue(path.read_text().startswith(before))
        rows = [json.loads(x) for x in path.read_text().splitlines()]
        self.assertEqual(rows[2]["parentUuid"], rows[1]["uuid"])
        self.assertEqual(self.both()[0], "same")
        self.say(self.server, self.work / NAME, sid, "next job")
        self.assertEqual(self.both()[0], "server")
        self.say(self.mac, self.root, copy, "and here too")
        self.assertEqual(self.both()[0], "both")

    def test_newer_unrelated_conversation_wins(self):
        self.say(self.server, self.work / NAME, str(uuid.uuid4()), "older")
        self.say(self.mac, self.root, str(uuid.uuid4()), "newer")
        side, chat, twin = self.both()
        self.assertEqual((side, chat["last"], twin), ("mac", "newer", None))
        self.say(self.server, self.work / NAME, str(uuid.uuid4()), "newest")
        self.assertEqual(self.both()[1]["last"], "newest")

    def test_private_lines_and_scripts_are_left_behind(self):
        key = "ghp_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5"
        self.say(
            self.mac, self.root, str(uuid.uuid4()),
            "keep this\nDB_PASSWORD=hunter2\nand this", "use " + key,
        )
        self.say(self.mac, self.root, str(uuid.uuid4()), "scripted", entrypoint="sdk-cli")
        side, mac, _ = self.both()
        self.assertEqual(side, "mac")
        sent = json.dumps(self.back(mac, None)[1])
        self.assertIn("keep this", sent)
        self.assertIn("and this", sent)
        for private in ("hunter2", key, "scripted"):
            self.assertNotIn(private, sent)

    def test_long_conversation_starts_from_its_summary(self):
        sid = str(uuid.uuid4())
        self.say(self.mac, self.root, sid, "ancient")
        self.say(self.mac, self.root, sid, "summary so far", isCompactSummary=True)
        path = self.say(self.mac, self.root, sid, "latest")
        self.assertEqual(
            [t[3] for t in handover.turns(path, {})], ["summary so far", "latest"]
        )


if __name__ == "__main__":
    unittest.main()
