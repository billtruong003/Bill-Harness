"""Phase 1 tests: fail-fast, dry->post cache, cmd memoization, tiered ratchet, quarantine, log trim, test budget."""
import json
import os
import sys
import unittest

from tests.support import Project
import checks
from dsl import C, T as Task, cmd
from quarantine import QuarantineStore

PY = sys.executable.replace("\\", "/")


class FailFastAndCache(unittest.TestCase):
    def setUp(self):
        self.counter_script = """
import sys
p = sys.argv[1]
n = 0
try:
    with open(p) as f:
        n = int(f.read().strip())
except OSError:
    pass
with open(p, "w") as f:
    f.write(str(n + 1))
print("ran_count=" + str(n + 1))
"""
        data = f'''
from dsl import T, C, cmd, gate_task
PHASE = {{"key": "A", "order": 1, "name": "A", "goal": "g", "gate": "x", "armed": True}}
TASKS = [
    T("T-A-01", "fast task", "A", 1, "S", new=["src/a.py"], work="w",
      criteria=[
          C("fast test", cmd(["{PY}", "count.py", "fast.cnt"], name="fast", expect="ran_count")),
          C("full suite", cmd(["{PY}", "count.py", "full.cnt"], name="full", expect="ran_count", tier="full")),
          C("group suite", cmd(["{PY}", "count.py", "group.cnt"], name="group", expect="ran_count", tier="group")),
      ]),
    gate_task("A", 2, "ok"),
]
'''
        self.p = Project(
            data=data,
            extra={"count.py": self.counter_script},
            cfg={
                "project_name": "Fast",
                "reviewer": "Bill",
                "always_allowed": ["fast.cnt", "full.cnt", "group.cnt"],
                "scope_ignore": ["fast.cnt", "full.cnt", "group.cnt"],
            },
        )
        self.p.write(".gitignore", "*.cnt\n")
        self.p.commit("gitignore")
        self.p.run("init")
        self.p.commit("state")

    def tearDown(self):
        self.p.close()

    def count(self, name):
        path = os.path.join(self.p.root, name)
        if not os.path.exists(path):
            return 0
        with open(path, encoding="utf8") as f:
            return int(f.read().strip())

    def test_fail_fast_skips_heavy_checks_when_scope_or_result_fails(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.p.write("src/a.py", "x = 1\n")
        # Missing result file -> C-RESULT fails -> heavy cmd must NOT run
        code, out = self.p.run("post", "T-A-01", "--dry")
        self.assertEqual(1, code)
        self.assertEqual(0, self.count("fast.cnt"), "fail-fast must skip heavy test command")

        # --all disables fail-fast and runs the command anyway
        code, _ = self.p.run("post", "T-A-01", "--dry", "--all")
        self.assertEqual(1, code)
        self.assertEqual(1, self.count("fast.cnt"))

    def test_dry_post_cache_reused_by_real_post_until_tree_changes(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.p.write("src/a.py", "x = 1\n")
        self.p.result_file("T-A-01")

        code, _ = self.p.run("post", "T-A-01", "--dry")
        self.assertEqual(0, code)
        self.assertEqual(1, self.count("fast.cnt"))

        # Real post with unchanged files reuses dry cache (still 1 run!)
        code, out = self.p.run("post", "T-A-01", "--json")
        self.assertEqual(0, code)
        self.assertEqual(1, self.count("fast.cnt"), "real post must reuse dry cache when tree_sha matches")
        self.assertTrue(json.loads(out).get("cached_from_dry"))

        # Editing 1 byte invalidates cache -> re-runs test
        self.p.write("src/a.py", "x = 2\n")
        code, out = self.p.run("post", "T-A-01", "--json")
        self.assertEqual(0, code)
        self.assertEqual(2, self.count("fast.cnt"))
        self.assertFalse(json.loads(out).get("cached_from_dry", False))

    def test_tiered_ratchet_runs_fast_on_post_and_group_on_audit(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.p.write("src/a.py", "x = 1\n")
        self.p.result_file("T-A-01")

        self.assertEqual(0, self.p.run("post", "T-A-01")[0])
        self.assertEqual(1, self.count("fast.cnt"))
        self.assertEqual(0, self.count("group.cnt"), "group tier skipped on normal task post")
        self.assertEqual(0, self.count("full.cnt"), "full tier skipped on normal task post")

        self.assertEqual(0, self.p.run("finish", "T-A-01", "done")[0])
        self.assertEqual(0, self.p.run("audit", "--phase", "A")[0])
        self.assertEqual(1, self.count("group.cnt"), "group tier runs on audit")
        self.assertEqual(0, self.count("full.cnt"), "full tier still skipped on group audit")


class QuarantineAndCompression(unittest.TestCase):
    def setUp(self):
        self.p = Project(cfg={"project_name": "Q", "reviewer": "Bill", "flaky_threshold": 2})

    def tearDown(self):
        self.p.close()

    def test_cmd_memoization_runs_identical_command_once(self):
        calls = []

        def fake_sh(cmd_args, cwd=None, timeout=0, env=None):
            calls.append(cmd_args)
            return 0, "ok"

        ctx = checks.Ctx(self.p.root, self.p.harness, {"project_name": "Q"}, os.path.join(self.p.root, "logs"), sh=fake_sh)
        task = Task("T-A-01", "t", "A", 1, "S", work="w", criteria=[])
        c = cmd(["pytest", "-q"], name="unit")
        self.assertEqual(checks.PASS, checks.run_one(ctx, task, c)["exit"])
        self.assertEqual(checks.PASS, checks.run_one(ctx, task, c)["exit"])
        self.assertEqual(1, len(calls))

    def test_flaky_retry_records_and_auto_quarantines_after_threshold(self):
        attempts = {"n": 0}

        def flaky_sh(cmd_args, cwd=None, timeout=0, env=None):
            attempts["n"] += 1
            if attempts["n"] in (1, 3):
                return 1, "AssertionError: transient timing glitch"
            return 0, "passed"

        task = Task("T-A-01", "t", "A", 1, "S", work="w", criteria=[])
        chk = cmd(["pytest", "test_net.py"], name="net", flaky_retry=True)

        # First flake: passes on retry, watching (not yet quarantined)
        ctx1 = checks.Ctx(self.p.root, self.p.harness, {"flaky_threshold": 2}, os.path.join(self.p.root, "logs/1"), sh=flaky_sh)
        r1 = checks.run_one(ctx1, task, chk)
        self.assertEqual(checks.PASS, r1["exit"])
        self.assertTrue(r1["meta"]["flaky"])
        self.assertFalse(r1["meta"]["quarantined"])

        # Second flake: auto-quarantined
        ctx2 = checks.Ctx(self.p.root, self.p.harness, {"flaky_threshold": 2}, os.path.join(self.p.root, "logs/2"), sh=flaky_sh)
        r2 = checks.run_one(ctx2, task, chk)
        self.assertEqual(checks.PASS, r2["exit"])
        self.assertTrue(r2["meta"]["quarantined"])

        store = QuarantineStore(self.p.harness)
        self.assertTrue(store.is_quarantined("C-CMD[net]"))

        # CLI list & clear
        code, out = self.p.run("quarantine", "list")
        self.assertEqual(0, code)
        self.assertIn("QUARANTINED", out)
        self.assertIn("C-CMD[net]", out)

        code, out = self.p.run("quarantine", "clear", "C-CMD[net]")
        self.assertEqual(0, code)
        self.assertFalse(QuarantineStore(self.p.harness).is_quarantined("C-CMD[net]"))

    def test_trim_failure_log_compresses_500_lines_keeping_signal(self):
        noise = [f"2026-12-10 INFO framework line {i}" for i in range(480)]
        signal = [
            "FAILED tests/test_auth.py::test_token_expiry",
            "AssertionError: expected 401 got 200",
        ]
        raw = "\n".join(noise[:200] + signal + noise[200:])
        trimmed = checks.trim_failure_log(raw, max_lines=30)
        self.assertLessEqual(len(trimmed), 30)
        joined = "\n".join(trimmed)
        self.assertIn("test_token_expiry", joined)
        self.assertIn("AssertionError: expected 401 got 200", joined)

    def test_test_budget_warns_or_fails_on_bloated_test_files(self):
        base = self.p.git("rev-parse", "HEAD").strip()
        bloated = "\n".join(f"def test_case_{i}(): assert {i} == {i}" for i in range(40)) + "\n"
        self.p.write("tests/test_bloat.py", bloated)
        task = Task("T-A-01", "t", "A", 1, "S", new=["tests/test_bloat.py"], work="w", criteria=[])

        ctx_warn = checks.Ctx(self.p.root, self.p.harness, {"test_budget": {"S": 20}}, os.path.join(self.p.root, "logs/w"))
        r_warn = checks.check_test_budget(ctx_warn, task, base)
        self.assertIsNotNone(r_warn)
        self.assertEqual(checks.PASS, r_warn["exit"])
        self.assertTrue(r_warn["meta"]["test_budget_exceeded"])

        ctx_fail = checks.Ctx(
            self.p.root,
            self.p.harness,
            {"test_budget": {"S": 20}, "test_budget_mode": "fail"},
            os.path.join(self.p.root, "logs/f"),
        )
        r_fail = checks.check_test_budget(ctx_fail, task, base)
        self.assertEqual(checks.FAIL, r_fail["exit"])


if __name__ == "__main__":
    unittest.main()
