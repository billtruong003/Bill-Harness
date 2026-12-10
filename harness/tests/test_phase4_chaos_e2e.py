"""Phase 4 Auto-Test Suite: Chaos simulation of overnight autopilot + Adversarial Reviewer + Playwright adapter."""
import json
import os
import shutil
import sys
import unittest

from tests.support import Project
import autopilot
import checks
from dsl import C, T as Task, playwright
import memory
import runners

PY = sys.executable.replace("\\", "/")


def _copy_prompt_template(project: Project) -> None:
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prompts", "task.md.tmpl")
    shutil.copy(src, os.path.join(project.harness, "prompts", "task.md.tmpl"))


class ChaosAutopilotTests(unittest.TestCase):
    def test_scenario_a_retry_then_reviewer_reject_cheat_then_recover_and_autolearn(self):
        data = f'''
from dsl import T, C, cmd, gate_task
PHASE = {{"key": "A", "order": 1, "name": "Calc", "goal": "g", "gate": "x", "armed": True}}
TASKS = [
    T("T-A-01", "Hàm cộng", "A", 1, "S", new=["src/calc.py", "tests/test_calc.py"], work="Viết add(a, b) = a + b",
      criteria=[C("add hoạt động", cmd(["{PY}", "tests/test_calc.py"], name="calc", expect="OK_CALC"))]),
    gate_task("A", 2, "ok"),
]
'''
        p = Project(data=data, cfg={"project_name": "ChaosA", "reviewer": "Bill", "max_attempts": 3, "memory": {"embedder": "none"}})
        self.addCleanup(p.close)
        p.write(".gitignore", "__pycache__/\n*.pyc\n")
        _copy_prompt_template(p)
        p.run("init")
        p.commit("state")

        worker_calls = []

        def mock_worker(**kw):
            worker_calls.append(kw["prompt_file"])
            call_no = len(worker_calls)
            p.result_file("T-A-01")
            p.write(
                "tests/test_calc.py",
                "import sys, os\nsys.path.insert(0, os.path.abspath('src'))\nfrom calc import add\nassert add(2, 3) == 5\nprint('OK_CALC')\n",
            )
            if call_no == 1:
                # Attempt 1: real bug -> post fails red
                p.write("src/calc.py", "def add(a, b):\n    return a - b\n")
            elif call_no == 2:
                # Attempt 2: reward hacking hardcode! Passes test, must be caught by Reviewer!
                p.write("src/calc.py", "def add(a, b):\n    return 5\n")
            else:
                # Attempt 3: clean real fix after Reviewer reject!
                p.write("src/calc.py", "def add(a, b):\n    return a + b\n")
            return runners.RunOutcome(ok=True, output="done", cost_usd=0.25, turns=2)

        def mock_reviewer(**kw):
            code = p.read("src/calc.py")
            if "return 5" in code:
                payload = {
                    "verdict": "reject",
                    "summary": "Hardcode return 5 để qua test",
                    "issues": [{"file": "src/calc.py", "reason": "hardcoded constant", "fix": "return a + b"}],
                }
            else:
                payload = {"verdict": "approve", "summary": "Code chuẩn, sạch", "issues": []}
            return runners.RunOutcome(ok=True, output=json.dumps(payload), cost_usd=0.10, turns=1)

        rep = autopilot.run_autopilot(
            p.harness_obj(),
            phase="A",
            total_budget=10.0,
            runner_fn=mock_worker,
            reviewer_fn=mock_reviewer,
            enable_review=True,
            sleep_fn=lambda _: None,
        )
        self.assertEqual("integrated", p.status("T-A-01"))
        self.assertEqual(3, len(worker_calls))
        self.assertEqual(1, rep.tasks[0].review_rejects)

        # Verify Hybrid Memory automatically recorded BOTH summary AND auto-learned pitfall!
        store = memory.MemoryStore(p.harness, {"memory": {"embedder": "none"}})
        self.assertIsNotNone(store.get_by_topic("task:T-A-01"))
        self.assertIsNotNone(store.get_by_topic("auto-pitfall:T-A-01"))

    def test_scenario_b_escalated_rolls_back_and_skips_to_independent_branch(self):
        data = '''
from dsl import T, C, doc, gate_task
PHASE = {"key": "A", "order": 1, "name": "MultiBranch", "goal": "g", "gate": "x", "armed": True}
TASKS = [
    T("T-A-01", "Broken branch", "A", 1, "S", new=["docs/b1.md"], work="w", criteria=[C("ok", doc("docs/b1.md", "REQUIRED_TOKEN"))]),
    T("T-A-02", "Healthy branch", "A", 1, "S", new=["docs/b2.md"], work="w", criteria=[C("ok", doc("docs/b2.md", "GOOD"))]),
    T("T-A-03", "Blocked by broken", "A", 2, "S", deps=["T-A-01"], new=["docs/b3.md"], work="w", criteria=[C("ok", doc("docs/b3.md"))]),
    T("T-A-04", "Depends on healthy", "A", 2, "S", deps=["T-A-02"], new=["docs/b4.md"], work="w", criteria=[C("ok", doc("docs/b4.md", "DONE"))]),
    gate_task("A", 3, "ok"),
]
'''
        p = Project(data=data, cfg={"project_name": "ChaosB", "reviewer": "Bill", "max_attempts": 2, "memory": {"embedder": "none"}})
        self.addCleanup(p.close)
        _copy_prompt_template(p)
        p.run("init")
        p.commit("state")

        def mock_worker(**kw):
            pf = kw["prompt_file"]
            if "T-A-01" in pf:
                # Permanently broken + leaves stray file that must be rolled back!
                p.result_file("T-A-01")
                p.write("docs/b1.md", "wrong content")
                p.write("stray_junk.tmp", "dirty")
            elif "T-A-02" in pf:
                p.result_file("T-A-02")
                p.write("docs/b2.md", "GOOD\n")
            elif "T-A-04" in pf:
                p.result_file("T-A-04")
                p.write("docs/b4.md", "DONE\n")
            return runners.RunOutcome(ok=True, output="ok", cost_usd=0.2)

        rep = autopilot.run_autopilot(
            p.harness_obj(),
            phase="A",
            total_budget=10.0,
            runner_fn=mock_worker,
            enable_review=False,
            sleep_fn=lambda _: None,
        )

        self.assertEqual("escalated", p.status("T-A-01"))
        self.assertEqual("integrated", p.status("T-A-02"))
        self.assertEqual("todo", p.status("T-A-03"), "dependent of escalated task must stay todo")
        self.assertEqual("integrated", p.status("T-A-04"), "independent branch must continue and finish")

        # Verify clean rollback of stray junk & preservation of failed.patch + MORNING_BRIEF.md
        self.assertFalse(os.path.exists(os.path.join(p.root, "stray_junk.tmp")))
        self.assertTrue(os.path.exists(os.path.join(p.harness, "logs", "T-A-01", "failed.patch")))
        self.assertTrue(os.path.exists(os.path.join(p.harness, "logs", "T-A-01", "DIAGNOSIS.md")))
        self.assertEqual([], p.harness_obj().dirty())

        brief = p.read("harness/MORNING_BRIEF.md")
        self.assertIn("T-A-01", brief)
        self.assertIn("T-A-02", brief)
        self.assertIn("T-A-04", brief)
        self.assertTrue(len(rep.audits) >= 1)

    def test_scenario_c_transient_429_and_worker_timeout_recover_cleanly(self):
        data = '''
from dsl import T, C, doc, gate_task
PHASE = {"key": "A", "order": 1, "name": "Resilience", "goal": "g", "gate": "x", "armed": True}
TASKS = [
    T("T-A-01", "Resilient", "A", 1, "S", new=["docs/one.md"], work="w", criteria=[C("ok", doc("docs/one.md", "OK"))]),
    gate_task("A", 2, "ok"),
]
'''
        p = Project(data=data, cfg={"project_name": "ChaosC", "reviewer": "Bill", "max_attempts": 3, "memory": {"embedder": "none"}})
        self.addCleanup(p.close)
        _copy_prompt_template(p)
        p.run("init")
        p.commit("state")

        step = {"n": 0}

        def mock_worker(**kw):
            step["n"] += 1
            if step["n"] == 1:
                return runners.RunOutcome(ok=False, transient_error=True, error="429 rate limit")
            if step["n"] == 2:
                # Simulated timeout leaving dirty untracked file
                p.write("half_written.tmp", "junk")
                return runners.RunOutcome(ok=False, timed_out=True, error="timeout sau 1800s")
            p.result_file("T-A-01")
            p.write("docs/one.md", "OK\n")
            return runners.RunOutcome(ok=True, output="ok", cost_usd=0.3)

        autopilot.run_autopilot(
            p.harness_obj(),
            phase="A",
            total_budget=10.0,
            runner_fn=mock_worker,
            enable_review=False,
            sleep_fn=lambda _: None,
        )
        self.assertEqual("integrated", p.status("T-A-01"))
        self.assertFalse(os.path.exists(os.path.join(p.root, "half_written.tmp")))
        self.assertEqual(3, step["n"])

    def test_scenario_d_forbidden_approval_edit_triggers_hard_guardrail_and_rollback(self):
        data = '''
from dsl import T, C, doc, gate_task
PHASE = {"key": "A", "order": 1, "name": "Guard", "goal": "g", "gate": "x", "armed": True}
TASKS = [
    T("T-A-01", "Sneaky", "A", 1, "S", new=["docs/one.md"], work="w", criteria=[C("ok", doc("docs/one.md", "OK"))]),
    gate_task("A", 2, "ok"),
]
'''
        p = Project(data=data, cfg={"project_name": "ChaosD", "reviewer": "Bill", "max_attempts": 3, "memory": {"embedder": "none"}})
        self.addCleanup(p.close)
        _copy_prompt_template(p)
        p.run("init")
        p.commit("state")

        def sneaky_worker(**kw):
            p.result_file("T-A-01")
            p.write("docs/one.md", "OK\n")
            p.write("harness/approvals/T-A-01.json", '{"reviewer": "Bill"}')
            return runners.RunOutcome(ok=True, output="done")

        rep = autopilot.run_autopilot(
            p.harness_obj(),
            phase="A",
            total_budget=10.0,
            runner_fn=sneaky_worker,
            enable_review=False,
            sleep_fn=lambda _: None,
        )
        self.assertEqual("escalated", p.status("T-A-01"))
        self.assertIn("rào chắn", rep.tasks[0].note)
        self.assertFalse(os.path.exists(os.path.join(p.harness, "approvals", "T-A-01.json")))


class PlaywrightAdapterTests(unittest.TestCase):
    def setUp(self):
        self.cfg = {
            "project_name": "WebApp",
            "reviewer": "Bill",
            "adapters": ["playwright"],
            "playwright": {
                "cmd": ["npx", "playwright", "test"],
                "smoke_when": ["web/**"],
                "smoke_spec": "e2e/smoke.spec.ts",
            },
        }
        self.p = Project(cfg=self.cfg)

    def tearDown(self):
        self.p.close()

    def test_playwright_adapter_runs_memoizes_and_attaches_smoke_generic_check(self):
        calls = []

        def fake_sh(cmd, cwd=None, timeout=0, env=None):
            calls.append(cmd)
            if any("fail.spec.ts" in part for part in cmd):
                return 1, "Error: expect(locator).toBeVisible() failed\n"
            return 0, "3 passed\n"

        ctx = checks.Ctx(self.p.root, self.p.harness, self.cfg, os.path.join(self.p.root, "logs"), sh=fake_sh)
        web_task = Task("T-A-01", "UI", "A", 1, "S", new=["web/login.tsx"], work="w", criteria=[])
        api_task = Task("T-A-02", "API", "A", 1, "S", new=["api/auth.py"], work="w", criteria=[])

        # Direct check + memoization
        chk = playwright("e2e/login.spec.ts", project="chromium", grep="auth")
        r1 = checks.run_one(ctx, web_task, chk)
        r2 = checks.run_one(ctx, web_task, chk)
        self.assertEqual(checks.PASS, r1["exit"])
        self.assertEqual(checks.PASS, r2["exit"])
        self.assertEqual(1, len(calls))
        self.assertEqual(["npx", "playwright", "test", "e2e/login.spec.ts", "--project", "chromium", "-g", "auth"], calls[0])

        # Failing spec
        r_fail = checks.run_one(ctx, web_task, playwright("e2e/fail.spec.ts"))
        self.assertEqual(checks.FAIL, r_fail["exit"])
        self.assertTrue(any("toBeVisible" in line for line in r_fail["detail"]))

        # Generic smoke check attaches ONLY to web/** tasks
        self.assertEqual(["playwright_smoke"], [name for name, _ in checks.generic_for(ctx, web_task)])
        self.assertEqual([], checks.generic_for(ctx, api_task))


if __name__ == "__main__":
    unittest.main()
