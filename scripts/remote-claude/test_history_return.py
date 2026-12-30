import json
import tempfile
import unittest
from pathlib import Path

from history_return import convert, workspaces

SERVER = "/home/dev/.local/share/cloud-code/work/"


class Return(unittest.TestCase):
    def test_converts_paths_and_drops_live_state(self):
        rows = [
            dict(type="user", cwd=SERVER + "cc-app-1", sessionId="old", message=dict(
                role="user", content=f"see {SERVER}cc-app-2/a.php and {SERVER}cc-gone-3/b")),
            dict(type="bridge-session", sessionId="old"),
            dict(type="session-owner", sessionId="old"),
            dict(type="assistant", cwd=SERVER + "cc-app-1/sub", sessionId="old"),
        ]
        lines = [json.dumps(r) for r in rows] + ['{"type":"user","cut']
        out = [
            json.loads(x)
            for x in convert(
                lines, "new", "/Users/me/app-2", {"cc-app-2": "/Users/me/app-2"}
            )
        ]
        self.assertEqual([r["type"] for r in out], ["user", "assistant"])
        self.assertEqual({r["sessionId"] for r in out}, {"new"})
        self.assertEqual({r["cwd"] for r in out}, {"/Users/me/app-2"})
        self.assertEqual(
            out[0]["message"]["content"],
            f"see /Users/me/app-2/a.php and {SERVER}cc-gone-3/b",
        )

    def test_linked_folder_also_offers_its_parent(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            for name in ("cc-app-1", "cc-app-2"):
                (base / name).mkdir()
                (base / name / "active").write_text("/Users/me/" + name)
            (base / "cc-app-2/linked.json").write_text('{"parent": "cc-app-1"}')
            names, folders = workspaces(base, Path("/Users/me/x"), "cc-app-2")
            self.assertEqual(names, ["cc-app-2", "cc-app-1"])
            self.assertEqual(folders["cc-app-1"], "/Users/me/cc-app-1")


if __name__ == "__main__":
    unittest.main()
