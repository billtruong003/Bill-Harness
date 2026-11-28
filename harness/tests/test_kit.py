"""Kit features that are not tied to one stack: the cmd check, config-driven generic checks, reviewer name,
config-driven bootstrap items, extra always-allowed paths."""
import json
import os
import sys
import unittest

from tests.support import Project, CONFIG
import approvals
import bootstrap
import checks
import tasks
from dsl import C, T as Task, cmd, doc, manual

PY = sys.executable.replace("\\", "/")


class Base(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.close()
        tasks.EXTRA_ALLOWED.clear()

    def ctx(self, **cfg):
        return checks.Ctx(self.p.root, self.p.harness, {**CONFIG, **cfg}, os.path.join(self.p.root, "logs"))


class CmdCheck(Base):
    def test_exit_zero_passes_and_anything_else_fails_with_the_output_tail(self):
        task = Task("T-A-01", "t", "A", 1, "S", work="w", criteria=[])
        ok = checks.run_one(self.ctx(), task, cmd([PY, "-c", "print('all 3 passed')"], name="unit"))
        self.assertEqual(checks.PASS, ok["exit"], ok)
        bad = checks.run_one(self.ctx(), task, cmd([PY, "-c", "import sys; print('boom'); sys.exit(4)"], name="unit"))
        self.assertEqual(checks.FAIL, bad["exit"])
        self.assertIn("thoát 4", bad["summary"])
        self.assertIn("boom", "\n".join(bad["detail"]))

    def test_expect_needs_the_text_in_the_output(self):
        task = Task("T-A-01", "t", "A", 1, "S", work="w", criteria=[])
        r = checks.run_one(self.ctx(), task, cmd([PY, "-c", "print('ran 0 tests')"], expect="test_cart"))
        self.assertEqual(checks.FAIL, r["exit"])

    def test_string_command_runs_in_the_shell_and_cwd_is_relative_to_the_root(self):
        self.p.write("sub/marker.txt", "here")
        task = Task("T-A-01", "t", "A", 1, "S", work="w", criteria=[])
        r = checks.run_one(self.ctx(), task, cmd("type marker.txt" if os.name == "nt" else "cat marker.txt", cwd="sub", expect="here"))
        self.assertEqual(checks.PASS, r["exit"], r)


class GenericChecks(Base):
    def test_configured_check_is_added_only_to_tasks_touching_its_paths(self):
        cfg = {"unity_code": [], "gameplay_code": [], "server_code": [],
               "generic_checks": [{"name": "lint", "when": ["src/**"], "check": cmd([PY, "-c", "pass"], name="lint")}]}
        web = Task("T-A-01", "t", "A", 1, "S", new=["src/app.js"], work="w", criteria=[])
        docs = Task("T-A-02", "t", "A", 1, "S", new=["docs/x.md"], work="w", criteria=[])
        self.assertEqual(["lint"], [n for n, _ in checks.generic_for(self.ctx(**cfg), web)])
        self.assertEqual([], checks.generic_for(self.ctx(**cfg), docs))
        self.assertEqual(checks.PASS, checks.generic_for(self.ctx(**cfg), web)[0][1]()["exit"])


class ReviewerName(Base):
    def test_only_the_configured_reviewer_counts(self):
        task = Task("T-A-02", "t", "A", 1, "S", work="w", criteria=[])
        self.p.approve("T-A-02", ["look"], reviewer="Lan")
        self.assertEqual(checks.PENDING, checks.run_one(self.ctx(), task, manual("look", "n"))["exit"], "config says Bill")
        r = checks.run_one(self.ctx(reviewer="Lan"), task, manual("look", "n"))
        self.assertEqual(checks.PASS, r["exit"])
        self.assertIn("Lan", r["summary"])

    def test_request_template_names_the_reviewer(self):
        self.assertIn("Lan", approvals.request_template("T-A-02", [("look", "n")], "Lan")["_huong_dan"])


class Bootstrap(Base):
    def test_items_come_from_config_and_unity_items_only_when_configured(self):
        class H:
            root = self.p.root
            cfg = {"bootstrap": {"env": [{"name": "python", "run": [PY, "--version"], "expect": "Python 3"},
                                         {"name": "missing tool", "run": ["no-such-tool-xyz"], "fix": "install it"}]}}
        names = [(n, ok) for n, ok, _ in bootstrap.env_items(H)]
        self.assertEqual([("git repo", True), ("python", True), ("missing tool", False)], names)
        self.assertEqual([], bootstrap.server_items(H))
        self.assertEqual([], bootstrap.device_items(H))


class AlwaysAllowed(Base):
    def test_config_paths_are_in_every_tasks_scope(self):
        task = Task("T-A-01", "t", "A", 1, "S", new=["src/a.js"], work="w", criteria=[])
        self.assertEqual(["package-lock.json"], checks.scope_violations(["src/a.js", "package-lock.json"], task))
        tasks.EXTRA_ALLOWED[:] = ["package-lock.json"]
        self.assertEqual([], checks.scope_violations(["src/a.js", "package-lock.json"], task))


if __name__ == "__main__":
    unittest.main()
