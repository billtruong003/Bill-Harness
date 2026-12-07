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


class FasterTasks(Base):
    """The 'too many tests' fixes: a task runs its own tests, other reds are a warning, files a tool rewrites by
    itself are not charged to the task. Gates keep the full suite."""

    def fake_run(self, cases, messages=None):
        seen = []

        def run(ctx, platform, assembly, category=None, names=None):
            seen.append(names)
            return {"cases": cases, "compile_errors": [], "messages": messages or {}}
        return seen, run

    def unity_task(self, tid="T-A-01", gate=False):
        from dsl import ut
        return Task(tid, "t", "A", 1, "S", gate=gate, work="w", criteria=[
            C("hud", ut("Game.Tests", "HudTests.ShowsHealth")),
            C("ammo", ut("Game.Tests", "AmmoTests")),
            C("other asm", ut("Other.Tests", "X.Y"))])

    def test_task_tests_only_runs_the_tasks_named_tests_of_that_assembly_in_one_run(self):
        seen, fake = self.fake_run({"Game.Tests.HudTests.ShowsHealth": "Passed", "Game.Tests.AmmoTests.Reload": "Passed"})
        old, checks.unity_run_tests = checks.unity_run_tests, fake
        try:
            task = self.unity_task()
            chk = task["criteria"][0]["checks"][0]
            r = checks.run_one(self.ctx(task_tests_only=True), task, chk)
            self.assertEqual(checks.PASS, r["exit"], r)
            self.assertEqual([["AmmoTests", "HudTests.ShowsHealth"]], seen, "both names of Game.Tests, not Other.Tests")
            seen.clear()
            checks.run_one(self.ctx(), task, chk)
            self.assertEqual([None], seen, "without the switch: the whole assembly")
            seen.clear()
            gate = self.unity_task("T-A-GATE", gate=True)
            checks.run_one(self.ctx(task_tests_only=True), gate, gate["criteria"][0]["checks"][0])
            self.assertEqual([None], seen, "a gate always runs everything")
        finally:
            checks.unity_run_tests = old

    def test_other_red_is_a_warning_logged_to_other_red_md_unless_config_says_fail(self):
        cases = {"Game.Tests.HudTests.ShowsHealth": "Passed", "Game.Tests.OldTests.Flaky": "Failed"}
        seen, fake = self.fake_run(cases, {"Game.Tests.OldTests.Flaky": "expected 3 got 2"})
        old, checks.unity_run_tests = checks.unity_run_tests, fake
        try:
            task = self.unity_task()
            chk = task["criteria"][0]["checks"][0]
            r = checks.run_one(self.ctx(), task, chk)
            self.assertEqual(checks.PASS, r["exit"], r)
            self.assertIn("cảnh báo", r["summary"])
            log = os.path.join(self.p.harness, "logs", "other_red.md")
            with open(log, encoding="utf8") as f:
                text = f.read()
            self.assertIn("T-A-01", text)
            self.assertIn("OldTests.Flaky", text)
            self.assertIn("expected 3 got 2", text)
            strict = checks.run_one(self.ctx(other_red="fail"), task, chk)
            self.assertEqual(checks.FAIL, strict["exit"], "other_red=fail keeps the old strict rule")
        finally:
            checks.unity_run_tests = old

    def test_named_test_red_still_fails(self):
        seen, fake = self.fake_run({"Game.Tests.HudTests.ShowsHealth": "Failed"})
        old, checks.unity_run_tests = checks.unity_run_tests, fake
        try:
            task = self.unity_task()
            self.assertEqual(checks.FAIL, checks.run_one(self.ctx(), task, task["criteria"][0]["checks"][0])["exit"])
        finally:
            checks.unity_run_tests = old

    def test_scope_ignore_drops_files_a_tool_rewrites_by_itself(self):
        base = self.p.git("rev-parse", "HEAD").strip()
        self.p.write("docs/one.md", "hello")
        self.p.write("Assets/Packs/Mat.mat", "rewritten on load")
        self.p.commit("T-A-01: one")
        task = Task("T-A-01", "t", "A", 1, "S", new=["docs/one.md"], work="w", criteria=[])
        self.assertEqual(checks.FAIL, checks.check_scope(self.ctx(), task, base)["exit"])
        r = checks.check_scope(self.ctx(scope_ignore=["Assets/Packs/**"]), task, base)
        self.assertEqual(checks.PASS, r["exit"], r)
        self.assertIn("1 file tự ghi lại", r["summary"])
        self.assertEqual(checks.PASS, checks.check_scope(self.ctx(scope_unity_rewrites=["**/*.mat"]), task, base)["exit"],
                         "the older key name still works")

    def test_three_digit_ids(self):
        self.assertTrue(tasks.ID_RE.match("T-LAB-104"))
        self.assertTrue(tasks.ID_RE.match("T-A-01"))
        self.assertTrue(tasks.ID_RE.match("T-A-GATE"))
        self.assertFalse(tasks.ID_RE.match("T-A-1"))
        self.assertFalse(tasks.ID_RE.match("T-A-1000"))


class BootstrapUnityOnly(Base):
    def test_unity_without_spacetime_does_not_ask_for_dotnet_or_spacetime(self):
        class H:
            root = self.p.root
            cfg = {"unity": "C:/nowhere/Unity.exe"}
        names = [n for n, _, _ in bootstrap._unity_env_items(H)]
        self.assertEqual(["Unity editor", "không Editor nào đang mở project"], names)

        class NoUnity:
            root = self.p.root
            cfg = {}
        self.assertEqual([], bootstrap._unity_env_items(NoUnity))


class ReopenBase(unittest.TestCase):
    def setUp(self):
        from tests.support import Project as P
        self.p = P()

    def tearDown(self):
        self.p.close()

    def escalate(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        for _ in range(3):
            self.p.run("post", "T-A-01")
        self.assertEqual("escalated", self.p.status("T-A-01"))

    def test_reopen_base_moves_the_start_point_and_refuses_an_unknown_commit(self):
        self.escalate()
        self.p.write("docs/elsewhere.md", "another task's work")
        self.p.commit("other work")
        head = self.p.git("rev-parse", "HEAD").strip()
        self.assertEqual(1, self.p.run("reopen", "T-A-01", "--reason", "r", "--base", "nope123")[0])
        self.assertEqual("escalated", self.p.status("T-A-01"), "a bad --base changes nothing")
        self.assertEqual(0, self.p.run("reopen", "T-A-01", "--reason", "r", "--base", "HEAD")[0])
        rec = self.p.harness_obj().state["tasks"]["T-A-01"]
        self.assertEqual(head, rec["base"])
        self.assertEqual("running", rec["status"])


class HeadlessReopen(Base):
    def test_reopen_editor_adds_batchmode_only_when_configured(self):
        for headless, want in ((False, False), (True, True)):
            ctx = self.ctx(unity_cli="unity.exe", unity_headless=headless)
            calls = []
            ctx.sh = lambda args, timeout=None: calls.append(args) or (0, "")
            ctx.reopen_editor = True
            checks.reopen_editor(ctx)
            self.assertEqual(want, "--batchmode" in calls[0], calls)
            checks.reopen_editor(ctx)
            self.assertEqual(1, len(calls), "reopens once")
