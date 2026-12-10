"""Phase 0 tests: security hardening, bugfixes, adapter separation, finish, lesson, and --json."""
import json
import os
import shutil
import unittest

from tests.support import Project, DATA
import approvals
import checks
import config
import git_ops
import globs
import report
import tasks as T
from dsl import C, T as Task, doc


class SecurityHardening(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.run("init")
        self.p.commit("state")

    def tearDown(self):
        self.p.close()

    def test_integrate_rejects_edits_made_after_green_post(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.p.write("docs/one.md", "hello\n")
        self.p.result_file("T-A-01")
        self.assertEqual(0, self.p.run("post", "T-A-01")[0])

        # Sneaky edit after green post, then commit
        self.p.write("docs/one.md", "tampered after green post\n")
        self.p.commit("T-A-01: tampered")

        code, out = self.p.run("integrate", "T-A-01")
        self.assertEqual(1, code)
        self.assertIn("đã thay đổi sau lần post xanh", out)
        self.assertEqual("green", self.p.status("T-A-01"))

    def test_harness_prefix_commit_cannot_hide_source_files_outside_harness(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.p.write("docs/one.md", "hello\n")
        self.p.result_file("T-A-01")
        self.p.write("src/sneaky.py", "print('hack')\n")
        self.p.commit("harness: disguised source edit")

        code, out = self.p.run("post", "T-A-01", "--dry")
        self.assertEqual(1, code)
        self.assertIn("src/sneaky.py", out)

    def test_multi_ai_trailers_block_approvals_from_any_ai(self):
        for trailer in (
            "Co-Authored-By: Claude <noreply@anthropic.com>",
            "Co-Authored-By: Codex <noreply@openai.com>",
            "Co-Authored-By: Gemini <noreply@google.com>",
            "Co-Authored-By: Copilot <123+copilot@noreply@github.com>",
        ):
            self.p.approve("T-A-02", ["look"], trailer=trailer)
            items, reason = approvals.load(self.p.root, self.p.harness, "T-A-02", reviewer="Bill")
            self.assertEqual({}, items, trailer)
            self.assertIn("AI", reason, trailer)

    def test_reviewer_email_check_rejects_mismatched_committer_email(self):
        self.p.approve("T-A-02", ["look"])
        items, reason = approvals.load(
            self.p.root,
            self.p.harness,
            "T-A-02",
            reviewer="Bill",
            reviewer_email="strict@company.com",
        )
        self.assertEqual({}, items)
        self.assertIn("reviewer_email", reason)

        ok_items, ok_reason = approvals.load(
            self.p.root,
            self.p.harness,
            "T-A-02",
            reviewer="Bill",
            reviewer_email="bill@example.com",
        )
        self.assertEqual({"look": "ok"}, ok_items)
        self.assertEqual("", ok_reason)


class Bugfixes(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.run("init")
        self.p.commit("state")

    def tearDown(self):
        self.p.close()

    def test_touches_patterns_does_not_match_unrelated_files_for_star_ext(self):
        self.assertFalse(globs.touches_patterns(["docs/readme.md"], ["*.py"]))
        self.assertFalse(globs.touches_patterns(["src/app.js"], ["*.py"]))
        self.assertTrue(globs.touches_patterns(["main.py"], ["*.py"]))
        self.assertTrue(globs.touches_patterns(["src/a.py"], ["**/*.py"]))
        self.assertTrue(globs.touches_patterns(["Assets/Net/**"], ["Assets/**/*.cs"]))

    def test_multiple_files_patching_same_task_accumulate_instead_of_overwriting(self):
        p1 = 'from dsl import C, doc\nPATCH = {"T-A-01": {"work": "extra 1", "criteria": [C("c1", doc("docs/one.md"))]}}\n'
        p2 = 'from dsl import C, doc\nPATCH = {"T-A-01": {"work": "extra 2", "owns": ["README.md"], "criteria": [C("c2", doc("docs/one.md"))]}}\n'
        self.p.write("harness/tasks/b_patch1.py", p1)
        self.p.write("harness/tasks/c_patch2.py", p2)
        _, _, loaded = T.load(os.path.join(self.p.harness, "tasks"))
        t = T.by_id(loaded)["T-A-01"]
        self.assertIn("extra 1", t["work"])
        self.assertIn("extra 2", t["work"])
        self.assertEqual(3, len(t["criteria"]))
        self.assertIn("README.md", t["owns"])

    def test_prompt_works_without_rules_gen_md(self):
        src_tmpl = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prompts", "task.md.tmpl")
        shutil.copy(src_tmpl, os.path.join(self.p.harness, "prompts", "task.md.tmpl"))
        self.assertFalse(os.path.exists(os.path.join(self.p.harness, "rules.gen.md")))
        code, out = self.p.run("prompt", "T-A-01")
        self.assertEqual(0, code, out)
        self.assertIn("T-A-01", out)
        self.assertIn("(chưa có)", out)

    def test_reopen_rejects_unknown_task_id_without_polluting_state(self):
        code, out = self.p.run("reopen", "T-NOPE-99", "--reason", "test")
        self.assertEqual(1, code)
        self.assertIn("không có task T-NOPE-99", out)
        self.assertNotIn("T-NOPE-99", self.p.harness_obj().state["tasks"])

    def test_dirty_files_handles_git_renames_cleanly(self):
        self.p.write("docs/old.md", "hi\n")
        self.p.commit("add old")
        self.p.git("mv", "docs/old.md", "docs/new.md")
        dirty = git_ops.dirty_files(self.p.root)
        self.assertIn("docs/new.md", dirty)
        self.assertIn("docs/old.md", dirty)
        self.assertFalse(any("->" in p for p in dirty))

    def test_manual_pending_uses_structured_meta_not_string_slice(self):
        self.p.run("start", "T-A-01")
        self.p.write("docs/one.md", "hello\n")
        self.p.result_file("T-A-01")
        self.p.run("post", "T-A-01")
        self.p.commit("T-A-01")
        self.p.run("integrate", "T-A-01")
        self.p.commit("state")

        self.p.run("start", "T-A-02")
        self.p.write("docs/two.md", "ok\n")
        self.p.result_file("T-A-02")
        code, out = self.p.run("post", "T-A-02", "--json")
        self.assertEqual(3, code, out)
        data = json.loads(out)
        manual_row = next(r for r in data["rows"] if r["exit"] == checks.PENDING)
        self.assertEqual("look", manual_row["meta"]["manual_key"])


class UnifiedCliAndAdapters(unittest.TestCase):
    def setUp(self):
        self.p = Project(cfg={"project_name": "PurePython", "reviewer": "Lan", "adapters": []})
        self.p.run("init")
        self.p.commit("state")

    def tearDown(self):
        self.p.close()

    def test_pure_project_loads_zero_adapters_and_does_not_allow_unity_meta(self):
        h = self.p.harness_obj()
        self.assertEqual([], h.adapters)
        self.assertEqual([], config.adapter_names(h.cfg))
        task = Task("T-A-01", "t", "A", 1, "S", new=["docs/one.md"], work="w", criteria=[])
        bad = checks.scope_violations(["docs/one.md", "docs/one.md.meta"], task, adapters=h.adapters)
        self.assertEqual(["docs/one.md.meta"], bad)

    def test_finish_commits_integrates_and_commits_state_in_pure_python(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.p.write("docs/one.md", "hello\n")
        self.p.result_file("T-A-01")
        self.assertEqual(0, self.p.run("post", "T-A-01")[0])

        code, out = self.p.run("finish", "T-A-01", "xong task một")
        self.assertEqual(0, code, out)
        self.assertEqual("integrated", self.p.status("T-A-01"))
        self.assertEqual([], self.p.harness_obj().dirty())
        log = self.p.git("log", "--oneline", "-2")
        self.assertIn("harness: state after T-A-01", log)
        self.assertIn("T-A-01: xong task một", log)

    def test_finish_refuses_if_files_changed_after_post(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.p.write("docs/one.md", "hello\n")
        self.p.result_file("T-A-01")
        self.assertEqual(0, self.p.run("post", "T-A-01")[0])
        self.p.write("docs/one.md", "hello modified\n")

        code, out = self.p.run("finish", "T-A-01", "sneaky")
        self.assertEqual(1, code)
        self.assertIn("đã thay đổi sau lần post xanh", out)
        self.assertEqual("green", self.p.status("T-A-01"))

    def test_lesson_subcommand_adds_generates_and_lints(self):
        code, out = self.p.run(
            "lesson",
            "add",
            "--task",
            "T-A-01",
            "--check",
            "C-SCOPE",
            "--kind",
            "scope",
            "--symptom",
            "touched extra",
            "--cause",
            "forgot scope",
            "--fix",
            "check owns before editing",
        )
        self.assertEqual(0, code, out)
        self.assertIn("L-0001", out)
        code, out = self.p.run("lesson", "lint")
        self.assertEqual(0, code, out)
        self.assertIn("1 lesson, 0 lỗi", out)

    def test_json_flags_for_validate_status_next_audit(self):
        for argv, key in (
            (("validate", "--json"), "ok"),
            (("status", "--json"), "phases"),
            (("next", "--json"), "ready"),
            (("audit", "--json"), "rows"),
        ):
            code, out = self.p.run(*argv)
            self.assertEqual(0, code, out)
            parsed = json.loads(out)
            self.assertIn(key, parsed)

    def test_ideas_are_completely_optional_in_reports(self):
        data_no_ideas = DATA.replace('IDEAS = {"I1": {"name": "idea one", "group": "G"}}\n', "").replace(', ideas=["I1"]', "")
        p = Project(data=data_no_ideas, cfg={"project_name": "NoIdeas", "reviewer": "Lan"})
        try:
            self.assertEqual(0, p.run("validate")[0])
            p.run("init")
            h = p.harness_obj()
            self.assertNotIn("## Ý tưởng", report.tasks_md(h))
            self.assertNotIn("## Ý tưởng", report.status_md(h))
        finally:
            p.close()


if __name__ == "__main__":
    unittest.main()
