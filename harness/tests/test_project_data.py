"""The real task data of this project must stay sound. Runs without Unity or a server."""
import unittest

from tests.support import Project  # noqa: F401  (sets sys.path)
import tasks as T


class ProjectData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.phases, cls.ideas, cls.tasks = T.load()

    def test_data_has_no_problems(self):
        self.assertEqual([], T.problems(self.phases, self.ideas, self.tasks))

    def test_armed_phases_have_a_check_for_every_criterion(self):
        armed = {p["key"] for p in self.phases if p.get("armed")}
        self.assertEqual([], [m for m in T.missing(self.tasks) if T.by_id(self.tasks)[m[0]]["phase"] in armed])

    def test_every_named_test_belongs_to_exactly_one_assembly_or_project(self):
        seen = {}
        for t in self.tasks:
            for c in t["criteria"]:
                for chk in c["checks"]:
                    if chk["kind"] in ("unity_test", "dotnet_test"):
                        home = chk.get("assembly") or chk.get("project")
                        for name in chk["names"]:
                            self.assertEqual(home, seen.setdefault(name, home), f"{name} is claimed by two homes")

    def test_manual_keys_are_unique_inside_a_task(self):
        for t in self.tasks:
            keys = [k["key"] for c in t["criteria"] for k in c["checks"] if k["kind"] == "manual"]
            self.assertEqual(len(keys), len(set(keys)), t["id"])

    def test_deferred_tasks_say_why(self):
        for t in self.tasks:
            if t["defer"] is not None:
                self.assertGreater(len(t["defer"]), 10, t["id"])


if __name__ == "__main__":
    unittest.main()
