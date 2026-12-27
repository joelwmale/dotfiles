import json
import tempfile
import unittest
import uuid
from pathlib import Path

from history_copy import install, prepare


class History(unittest.TestCase):
    def test_safe_idempotent_copy(self):
        with tempfile.TemporaryDirectory() as t:
            project = Path(t).resolve()
            sid = str(uuid.uuid4())
            src = project / (sid + ".jsonl")
            dest = project / "result"

            def row(text, cwd=project, role="user", **kw):
                return json.dumps(
                    dict(
                        type=role,
                        cwd=str(cwd),
                        sessionId=sid,
                        uuid=str(uuid.uuid4()),
                        message=dict(role=role, content=text),
                        timestamp="2026-12-01T01:02:03Z",
                        **kw,
                    )
                )

            src.write_text(
                "\n".join(
                    [
                        row("history-smoke"),
                        row("answer", role="assistant"),
                        row("wrong", project.parent),
                        row([dict(type="tool_result", content="hidden")]),
                        row("DB_PASSWORD=private"),
                        row('token = "ghp_' + "AbCd1234z" * 4 + '"'),
                        row("hidden", isMeta=True),
                        row("SELECT * FROM users"),
                    ]
                )
            )
            payload = prepare(project, project, "cc-test")
            self.assertEqual(len(payload), 1)
            self.assertEqual(len(payload[0][1]), 2)
            self.assertEqual(install(dest, project, payload), 1)
            f = next(dest.glob("*.jsonl"))
            data = [json.loads(line) for line in f.read_text().splitlines()]
            self.assertEqual(data[1]["parentUuid"], data[0]["uuid"])
            self.assertNotEqual(data[0]["sessionId"], sid)
            self.assertNotIn("hidden", str(data))
            f.write_text("new remote edits")
            self.assertEqual(install(dest, project, payload), 0)
            self.assertEqual(f.read_text(), "new remote edits")


if __name__ == "__main__":
    unittest.main()
