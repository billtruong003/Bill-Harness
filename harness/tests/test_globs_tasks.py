import os
import textwrap
import unittest

from tests.support import Project  # noqa: F401  (sets sys.path)
import globs
import tasks as T
from dsl import C, T as Task, doc, manual


def phase(key="A", order=1, armed=True):
    return {"key": key, "order": order, "name": key, "goal": "g", "gate": "x", "armed": armed}


def gate(key="A", group=9):
    return Task(f"T-{key}-GATE", "gate", key, group, "S", gate=True, work="w", criteria=[C("ok", manual("gate", "n"))])


class Globs(unittest.TestCase):
    def test_double_star_crosses_folders_and_single_does_not(self):
        self.assertTrue(globs.match("a/b/c/d.cs", "a/**/*.cs"))
        self.assertTrue(globs.match("a/d.cs", "a/**/*.cs"))
        self.assertFalse(globs.match("a/b/d.cs", "a/*.cs"))
        self.assertTrue(globs.match("A\\b.CS", "a/*.cs"), "Windows paths and case")

    def test_norm_keeps_dotfiles_and_drops_only_a_leading_dot_slash(self):
        self.assertEqual(".gitignore", globs.norm(".gitignore"))
        self.assertEqual(".gitignore", globs.norm("./.gitignore"))
        self.assertEqual("a/b.cs", globs.norm("." + chr(92) + "a" + chr(92) + "b.cs"))
        self.assertTrue(globs.match(".gitattributes", ".gitattributes"))

    def test_overlap_is_conservative_but_tells_siblings_apart(self):
        self.assertTrue(globs.overlap("Net/**", "Net/Rooms.cs"))
        self.assertTrue(globs.overlap("Net/Rooms.cs", "net/rooms.cs"))
        self.assertFalse(globs.overlap("Server/Rooms*.cs", "Server/Roles.cs"))
        self.assertFalse(globs.overlap("Server/Rooms.cs", "Server/Roles.cs"))
        self.assertTrue(globs.overlap("Server/**", "Server/Lib/**"))


class TaskData(unittest.TestCase):
    def problems(self, tasks, phases=None, ideas=None, root="."):
        return T.problems(phases or [phase()], ideas or {}, tasks + [gate()], root)

    def task(self, n, group=1, **kw):
        kw.setdefault("work", "w")
        kw.setdefault("criteria", [C("c", doc("x.md"))])
        return Task(f"T-A-{n:02d}", "t", "A", group, "S", **kw)

    def test_sound_data_has_no_problems(self):
        self.assertEqual([], self.problems([self.task(1, new=["a.md"]), self.task(2, group=2, deps=["T-A-01"], new=["b.md"])]))

    def test_dependency_must_be_in_an_earlier_group(self):
        bad = self.problems([self.task(1, deps=["T-A-02"]), self.task(2)])
        self.assertTrue(any("phải ở nhóm trước" in b for b in bad), bad)

    def test_same_group_tasks_may_not_share_files(self):
        bad = self.problems([self.task(1, new=["Net/**"]), self.task(2, new=["Net/Rooms.cs"])])
        self.assertTrue(any("đụng file" in b for b in bad), bad)
        ok = self.problems([self.task(1, new=["Net/**"]), self.task(2, group=2, new=["Net/Rooms.cs"])])
        self.assertFalse(any("đụng file" in b for b in ok), ok)

    def test_owned_file_must_exist_or_be_created_earlier(self):
        bad = self.problems([self.task(1, owns=["nowhere/file.cs"])])
        self.assertTrue(any("chưa có" in b for b in bad), bad)
        ok = self.problems([self.task(1, new=["nowhere/file.cs"]), self.task(2, group=2, owns=["nowhere/file.cs"])])
        self.assertFalse(any("chưa có" in b for b in ok), ok)

    def test_moved_files_are_removes_not_owns(self):
        moved = self.task(1, removes=["old/place.cs"], new=["new/place.cs"])
        self.assertFalse(any("chưa có" in b for b in self.problems([moved])), "a removed file need not exist")
        self.assertIn("old/place.cs", T.allowed_paths(moved))
        clash = self.problems([moved, self.task(2, owns=["old/place.cs"])])
        self.assertTrue(any("đụng file" in b for b in clash), clash)
        bad = self.problems([self.task(3, removes=["harness/approvals/x.json"])])
        self.assertTrue(any("cấm" in b for b in bad), bad)

    def test_forbidden_paths_cannot_be_owned(self):
        bad = self.problems([self.task(1, new=["harness/approvals/T-A-01.json"])])
        self.assertTrue(any("cấm" in b for b in bad), bad)

    def test_every_idea_needs_a_task_unless_dropped(self):
        ideas = {"I1": {"name": "one", "group": "G"}, "I2": {"name": "two", "group": "G", "dropped": "not now"}}
        bad = self.problems([self.task(1)], ideas=ideas)
        self.assertTrue(any("I1" in b for b in bad), bad)
        self.assertFalse(any("I2" in b for b in bad), bad)

    def test_unknown_idea_duplicate_id_bad_size_and_empty_criteria(self):
        t = self.task(1, ideas=["NOPE"])
        dup = self.task(1)
        big = Task("T-A-03", "t", "A", 1, "XL", work="w", criteria=[C("c", doc("x.md"))])
        empty = Task("T-A-04", "t", "A", 1, "S", work="w", criteria=[])
        bad = "\n".join(self.problems([t, dup, big, empty]))
        for word in ("NOPE", "mã trùng", "XL", "không có tiêu chí"):
            self.assertIn(word, bad)

    def test_phase_needs_exactly_one_gate_in_the_last_group(self):
        bad = T.problems([phase()], {}, [self.task(1)], ".")
        self.assertTrue(any("đúng một task cổng" in b for b in bad), bad)
        bad = T.problems([phase()], {}, [self.task(1, group=5), gate(group=3)], ".")
        self.assertTrue(any("nhóm cuối" in b for b in bad), bad)

    def test_missing_lists_criteria_without_checks(self):
        t = Task("T-A-01", "t", "A", 1, "S", work="w", criteria=[C("has", doc("x.md")), C("has not")])
        self.assertEqual([("T-A-01", 2, "has not")], T.missing([t]))

    def test_gate_depends_on_every_task_of_its_phase_except_deferred(self):
        a, b = self.task(1), self.task(2, defer="later")
        self.assertEqual(["T-A-01"], T.effective_deps([a, b, gate()], gate()))


if __name__ == "__main__":
    unittest.main()
