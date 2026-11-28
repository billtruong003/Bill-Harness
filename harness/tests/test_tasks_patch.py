import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
from dsl import T, C  # noqa: E402
import tasks  # noqa: E402


class PatchTests(unittest.TestCase):
    def test_patch_appends_work_and_sets_defer(self):
        ts = [T("T-X-01", "a", "X", 1, "S", work="w", criteria=[C("c")])]
        tasks.apply_patches(ts, {"T-X-01": {"work": "more", "defer": "later", "criteria": [C("d")]}})
        self.assertEqual(ts[0]["work"], "w\nmore")
        self.assertEqual(ts[0]["defer"], "later")
        self.assertEqual(len(ts[0]["criteria"]), 2)

    def test_patch_can_clear_defer(self):
        ts = [T("T-X-01", "a", "X", 1, "S", work="w", criteria=[C("c")], defer="old")]
        tasks.apply_patches(ts, {"T-X-01": {"defer": None}})
        self.assertIsNone(ts[0]["defer"])

    def test_patch_for_unknown_task_fails(self):
        with self.assertRaises(KeyError):
            tasks.apply_patches([], {"T-X-09": {"work": "x"}})


if __name__ == "__main__":
    unittest.main()
