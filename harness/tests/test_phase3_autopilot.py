"""Phase 3 unit tests: model routing, transient backoff, reviewer parser, preflight, and approve CLI."""
import json
import os
import unittest

from tests.support import Project
import approvals
import reviewer
import runners


class RunnersAndReviewer(unittest.TestCase):
    def test_model_routing_by_size_retry_and_reviewer(self):
        cfg = {
            "autopilot": {
                "model": "default-m",
                "models": {"S": "fast-s", "L": "strong-l", "retry": "retry-xl", "reviewer": "rev-pro"},
            }
        }
        self.assertEqual("fast-s", runners.select_model(cfg, role="worker", size="S", attempt=1))
        self.assertEqual("default-m", runners.select_model(cfg, role="worker", size="M", attempt=1))
        self.assertEqual("strong-l", runners.select_model(cfg, role="worker", size="L", attempt=1))
        self.assertEqual("retry-xl", runners.select_model(cfg, role="worker", size="S", attempt=2))
        self.assertEqual("rev-pro", runners.select_model(cfg, role="reviewer", size="S", attempt=1))
        self.assertEqual("forced", runners.select_model(cfg, role="reviewer", size="S", override="forced"))

    def test_invoke_with_backoff_retries_transient_429_without_failing(self):
        calls = []
        sleeps = []

        def flaky_runner(**kwargs):
            calls.append(1)
            if len(calls) < 3:
                return runners.RunOutcome(ok=False, transient_error=True, error="429 rate limit")
            return runners.RunOutcome(ok=True, output="done", cost_usd=0.4)

        out = runners.invoke_with_backoff(flaky_runner, sleep_fn=sleeps.append, root=".", prompt_file="p", model="m", budget=1, timeout=10, stream_log="l", cfg={})
        self.assertTrue(out.ok)
        self.assertEqual(3, len(calls))
        self.assertEqual([5, 15], sleeps)

    def test_parse_review_json_handles_fenced_approve_reject_and_malformed(self):
        ok_raw = 'Here is my review:\n```json\n{"verdict": "approve", "summary": "Clean diff", "issues": []}\n```'
        dec = reviewer.parse_review_json(ok_raw)
        self.assertTrue(dec.approved)
        self.assertEqual("Clean diff", dec.summary)

        bad_raw = '{"verdict": "reject", "summary": "Hardcoded return", "issues": [{"file": "src/a.py", "reason": "returns constant 5", "fix": "compute a + b"}]}'
        dec2 = reviewer.parse_review_json(bad_raw)
        self.assertFalse(dec2.approved)
        self.assertEqual(1, len(dec2.issues))
        self.assertIn("src/a.py", dec2.format_feedback())

        broken = reviewer.parse_review_json("not json at all")
        self.assertFalse(broken.approved)
        self.assertTrue(broken.parse_error)


class PreflightAndApprove(unittest.TestCase):
    def setUp(self):
        data = '''
from dsl import T, C, cmd, doc, manual, gate_task
PHASE = {"key": "A", "order": 1, "name": "Phase A", "goal": "g", "gate": "x", "armed": True}
TASKS = [
    T("T-A-01", "weak cmd", "A", 1, "L",
      new=[f"src/f{i}.py" for i in range(9)],
      work="w",
      criteria=[C("runs", cmd(["python", "-c", "pass"], name="weak"))]),
    T("T-A-02", "manual doc", "A", 2, "S", new=["docs/two.md"], work="w",
      criteria=[C("exists", doc("docs/two.md")), C("human ok", manual("read", "Check clarity"))]),
    gate_task("A", 3, "ok"),
]
'''
        self.p = Project(data=data, cfg={"project_name": "Pre", "reviewer": "Bill"})
        self.p.run("init")
        self.p.commit("state")

    def tearDown(self):
        self.p.close()

    def test_preflight_warns_about_weak_cmd_and_oversized_L_task(self):
        code, out = self.p.run("preflight", "--phase", "A", "--json")
        self.assertEqual(0, code, out)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        joined = "\n".join(payload["warnings"])
        self.assertIn("thiếu expect", joined)
        self.assertIn("cỡ L đụng 9 đường dẫn", joined)

    def test_approve_cli_writes_and_commits_clean_approval_without_ai_trailer(self):
        code, out = self.p.run("approve", "T-A-02", "--key", "read", "--note", "Đã đọc kỹ, rõ ràng")
        self.assertEqual(0, code, out)
        items, reason = approvals.load(self.p.root, self.p.harness, "T-A-02", reviewer="Bill")
        self.assertEqual("", reason)
        self.assertEqual({"read": "Đã đọc kỹ, rõ ràng"}, items)


if __name__ == "__main__":
    unittest.main()
