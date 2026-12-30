import unittest
from unittest.mock import patch
from dashboard import collect


class Dashboard(unittest.TestCase):
    def test_bridge_matches_live_process_and_workspace(self):
        key = "cc-example-123456789abc"
        record = dict(
            pid=123,
            procStart=45,
            cwd=str(collect.work / key),
            bridgeSessionId="session_123456789abcdef",
        )
        stat = "123 (a name) " + "0 " * 19 + "45"
        with (
            patch.object(collect, "read", return_value=record),
            patch.object(collect.Path, "read_text", return_value=stat),
        ):
            self.assertEqual(collect.bridge_id(key, "123"), record["bridgeSessionId"])
            for field, invalid in [
                ("pid", 124),
                ("procStart", 44),
                ("cwd", "/tmp"),
                ("bridgeSessionId", "session_123456789abcdef/other"),
            ]:
                with self.subTest(field=field), patch.dict(record, {field: invalid}):
                    self.assertIsNone(collect.bridge_id(key, "123"))

    def test_label(self):
        with (
            patch.object(collect, "read", return_value={"example": "Example App"}),
            patch.object(collect, "run", side_effect=["example", "feature/one"]),
        ):
            self.assertEqual(
                collect.launch_label("cc-example-123456789abc"),
                "Example App · feature/one",
            )


if __name__ == "__main__":
    unittest.main()
