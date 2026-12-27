import unittest

from preview_names import label, select, suggest


class Names(unittest.TestCase):
    def test_normalise(self):
        self.assertEqual(suggest("sample", "master", True, "sample"), "sample")
        self.assertEqual(
            suggest("sample", "fix/ret-617-thing", False, "different"), "ret617"
        )
        self.assertEqual(suggest("sample", "RET-638-fix", False, "different"), "ret638")
        self.assertEqual(suggest("sample", "", False, "sample-ret-651"), "ret651")
        self.assertEqual(
            suggest("sample", "features/new cart", False, "different"),
            "sample-features-new-cart",
        )
        self.assertEqual(
            suggest("sample", "feat/ret-568-x", False, "sample-ret-567"), "ret568"
        )
        self.assertLessEqual(len(label("a" * 256)), 50)

    def test_never_guess_duplicate(self):
        rows = [("one", "fix/ret-518", "ret518"), ("two", "feat/ret-518", "ret518")]
        with self.assertRaises(ValueError):
            select(rows, "ret518")
        self.assertEqual(select(rows, "one"), rows[0])
        with self.assertRaises(ValueError):
            select(rows, "unknown")


if __name__ == "__main__":
    unittest.main()
