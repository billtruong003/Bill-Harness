import json
import os
import unittest

from tests.support import Project, DATA
import rules
import report


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.assertEqual(0, self.p.run("init")[0])
        self.p.commit("state")

    def tearDown(self):
        self.p.close()

    def do_first(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.p.write("docs/one.md", "hello\n")
        self.p.result_file("T-A-01")

    def test_happy_path_start_post_integrate(self):
        self.do_first()
        code, out = self.p.run("post", "T-A-01")
        self.assertEqual(0, code, out)
        self.assertEqual("green", self.p.status("T-A-01"))
        code, out = self.p.run("integrate", "T-A-01")
        self.assertEqual(1, code, "uncommitted work cannot be integrated")
        self.p.commit("T-A-01")
        self.assertEqual(0, self.p.run("integrate", "T-A-01")[0])
        self.assertEqual("integrated", self.p.status("T-A-01"))
        rec = self.p.harness_obj().state["tasks"]["T-A-01"]
        self.assertEqual(self.p.git("rev-parse", "HEAD").strip(), rec["commit"])

    def test_start_needs_dependencies_and_a_clean_tree(self):
        code, out = self.p.run("start", "T-A-02")
        self.assertEqual(1, code)
        self.assertIn("chờ T-A-01", out)
        self.p.write("stray.txt", "x")
        code, out = self.p.run("start", "T-A-01")
        self.assertEqual(1, code)
        self.assertIn("chưa sạch", out)

    def test_only_modified_state_file_counts_as_clean(self):
        self.p.write("harness/state.json", open(self.p.harness + "/state.json", encoding="utf8").read() + " ")
        self.assertEqual([], self.p.harness_obj().dirty(), "a modified state.json alone is clean")
        self.p.write("docs/x.md", "x")
        self.assertEqual(["docs/x.md"], self.p.harness_obj().dirty())

    def test_red_post_counts_attempts_escalates_and_needs_reopen(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        for attempt in (1, 2):
            self.assertEqual(1, self.p.run("post", "T-A-01")[0])
            self.assertEqual("red", self.p.status("T-A-01"))
        code, out = self.p.run("post", "T-A-01")
        self.assertEqual("escalated", self.p.status("T-A-01"))
        self.assertIn("escalated", out)
        self.assertTrue(os.path.exists(os.path.join(self.p.harness, "logs", "T-A-01", "DIAGNOSIS.md")))
        self.assertEqual(1, self.p.run("post", "T-A-01")[0], "escalated task cannot be posted")
        self.assertEqual(1, self.p.run("reopen", "T-A-01")[0], "reopen needs a reason")
        self.assertEqual(0, self.p.run("reopen", "T-A-01", "--reason", "Bill cho thêm lượt")[0])
        self.assertEqual("running", self.p.status("T-A-01"))
        self.assertEqual(3, self.p.harness_obj().state["tasks"]["T-A-01"]["attempts"], "attempts never go down")

    def test_each_post_keeps_its_own_log_folder(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.p.run("post", "T-A-01")
        self.p.run("post", "T-A-01")
        logs = sorted(os.listdir(os.path.join(self.p.harness, "logs", "T-A-01")))
        self.assertEqual(["1", "2"], logs)

    def test_dry_post_changes_nothing(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.assertEqual(1, self.p.run("post", "T-A-01", "--dry")[0])
        rec = self.p.harness_obj().state["tasks"]["T-A-01"]
        self.assertEqual(("running", 0, 0), (rec["status"], rec["attempts"], rec["posts"]))

    def test_out_of_scope_file_makes_the_post_red(self):
        self.do_first()
        self.p.write("somewhere/else.txt", "x")
        code, out = self.p.run("post", "T-A-01")
        self.assertEqual(1, code)
        self.assertIn("C-SCOPE", out)
        self.assertIn("somewhere/else.txt", out)

    def test_touching_approvals_from_a_task_is_out_of_scope(self):
        self.do_first()
        self.p.write("harness/approvals/T-A-01.json", "{}")
        code, out = self.p.run("post", "T-A-01")
        self.assertEqual(1, code)
        self.assertIn("cấm", out)

    def test_coordinator_harness_commits_are_not_the_tasks_changes(self):
        self.do_first()
        self.p.write("harness/tasks/a.py", open(os.path.join(self.p.harness, "tasks", "a.py"), encoding="utf8").read() + "\n# fix\n")
        self.p.git("add", "harness/tasks/a.py")
        self.p.git("commit", "-q", "-m", "harness: fix a check")
        code, out = self.p.run("post", "T-A-01")
        self.assertEqual(0, code, out)
        self.p.write("harness/tasks/a.py", open(os.path.join(self.p.harness, "tasks", "a.py"), encoding="utf8").read() + "# again\n")
        self.p.commit("T-A-01: sneaky edit of task data")
        code, out = self.p.run("post", "T-A-01")
        self.assertEqual(1, code)
        self.assertIn("harness/tasks/a.py", out)

    def test_another_finished_tasks_commit_inside_its_scope_is_not_this_tasks_change(self):
        self.finish_first()                       # T-A-01 integrated; it owns docs/one.md
        self.assertEqual(0, self.p.run("start", "T-A-02")[0])
        self.p.write("docs/one.md", "a later fix by T-A-01")
        self.p.commit("T-A-01: fix found while T-A-02 is open")
        self.p.write("docs/two.md", "x")
        self.p.result_file("T-A-02")
        code, out = self.p.run("post", "T-A-02", "--dry")
        self.assertNotIn("docs/one.md", out)
        self.p.write("somewhere/else.txt", "x")
        self.p.commit("T-A-01: disguised edit outside T-A-01's scope")
        code, out = self.p.run("post", "T-A-02", "--dry")
        self.assertIn("somewhere/else.txt", out, "a borrowed task id does not hide files outside that task's scope")

    def test_approval_committed_with_ai_trailer_is_a_scope_violation(self):
        self.do_first()
        self.p.approve("T-A-01", ["x"], trailer="Co-Authored-By: Claude <noreply@anthropic.com>")
        code, out = self.p.run("post", "T-A-01")
        self.assertEqual(1, code)
        self.assertIn("harness/approvals/T-A-01.json", out)

    def finish_first(self):
        self.do_first()
        self.p.run("post", "T-A-01")
        self.p.commit("T-A-01")
        self.assertEqual(0, self.p.run("integrate", "T-A-01")[0])
        self.p.commit("state")

    def test_manual_criterion_waits_for_bill_then_turns_green(self):
        self.finish_first()
        self.assertEqual(0, self.p.run("start", "T-A-02")[0])
        self.p.write("docs/two.md", "x")
        self.p.result_file("T-A-02")
        code, out = self.p.run("post", "T-A-02")
        self.assertEqual(3, code, out)
        self.assertEqual("pending-human", self.p.status("T-A-02"))
        request = os.path.join(self.p.harness, "logs", "T-A-02", "1", "approval-request.json")
        with open(request, encoding="utf8") as f:
            self.assertIn("look", json.load(f)["items"])
        self.p.commit("T-A-02")
        self.assertEqual(0, self.p.run("integrate", "T-A-02")[0], "code can land while the approval is owed")
        self.assertEqual(["look"], self.p.harness_obj().state["tasks"]["T-A-02"]["debt"])
        self.p.commit("state")
        self.p.approve("T-A-02", ["look"])
        self.assertEqual(0, self.p.run("audit")[0])
        self.assertEqual([], self.p.harness_obj().state["tasks"]["T-A-02"]["debt"], "audit clears paid debts")

    def test_audit_catches_a_regression_in_integrated_work(self):
        self.finish_first()
        self.assertEqual(0, self.p.run("audit")[0])
        os.remove(os.path.join(self.p.root, "docs", "one.md"))
        code, out = self.p.run("audit")
        self.assertEqual(1, code)
        self.assertIn("HỒI QUY T-A-01", out)

    def test_gate_opens_after_the_phase_and_needs_bill(self):
        self.finish_first()
        code, out = self.p.run("start", "T-A-GATE")
        self.assertEqual(1, code)
        self.assertIn("T-A-02", out)
        self.p.run("start", "T-A-02")
        self.p.write("docs/two.md", "x")
        self.p.result_file("T-A-02")
        self.p.run("post", "T-A-02")
        self.p.commit("T-A-02")
        self.p.run("integrate", "T-A-02")
        self.p.commit("state")
        self.assertEqual(0, self.p.run("start", "T-A-GATE")[0])
        self.p.result_file("T-A-GATE")
        code, out = self.p.run("post", "T-A-GATE")
        self.assertEqual(3, code, out)
        self.assertIn("audit A: 2 task xanh, 1 task còn nợ duyệt", out)
        self.assertEqual(0, self.p.run("gate", "A")[0])
        with open(os.path.join(self.p.harness, "gates", "A", "REPORT.md"), encoding="utf8") as f:
            text = f.read()
        self.assertIn("T-A-02", text)
        self.assertIn("chờ người", text)
        self.p.commit("gate")
        code, out = self.p.run("integrate", "T-A-GATE")
        self.assertEqual(1, code, "a gate is not integrated before it is approved")
        self.assertIn("chờ duyệt", out)
        self.p.approve("T-A-GATE", ["gate"])
        self.assertEqual(0, self.p.run("post", "T-A-GATE")[0])
        self.p.commit("state")
        self.assertEqual(0, self.p.run("integrate", "T-A-GATE")[0])

    def test_gate_is_red_when_the_phase_regressed(self):
        self.finish_first()
        self.p.run("mark", "T-A-02", "not-applicable", "--reason", "not needed")
        self.p.commit("state")
        self.assertEqual(0, self.p.run("start", "T-A-GATE")[0])
        os.remove(os.path.join(self.p.root, "docs", "one.md"))
        code, out = self.p.run("post", "T-A-GATE", "--dry")
        self.assertEqual(1, code)
        self.assertIn("1/1 task đỏ", out)

    def test_adopt_takes_earlier_work_only_when_its_checks_pass(self):
        code, out = self.p.run("adopt", "T-A-01", "--commit", "abc1234", "--reason", "done before the harness")
        self.assertEqual(1, code, "nothing there yet")
        self.assertEqual("todo", self.p.status("T-A-01"))
        self.p.write("docs/one.md", "hello\n")
        self.p.commit("old work")
        self.assertEqual(0, self.p.run("adopt", "T-A-01", "--commit", "abc1234", "--reason", "done before the harness")[0])
        rec = self.p.harness_obj().state["tasks"]["T-A-01"]
        self.assertEqual(("integrated", True), (rec["status"], rec["legacy"]))

    def test_state_file_refuses_fewer_attempts(self):
        self.p.run("start", "T-A-01")
        self.p.run("post", "T-A-01")
        h = self.p.harness_obj()
        h.state["tasks"]["T-A-01"]["attempts"] = 0
        with self.assertRaises(SystemExit):
            h.save()

    def test_next_lists_only_what_can_start(self):
        code, out = self.p.run("next")
        self.assertIn("T-A-01", out)
        self.assertNotIn("T-A-02", out)

    def test_sync_adds_new_tasks_and_retires_removed_ones(self):
        extra = DATA.replace('    T("T-A-GATE"', '    T("T-A-03", "third", "A", 2, "S", new=["docs/three.md"], work="w", criteria=[C("c", doc("docs/three.md"))]),\n    T("T-A-GATE"')
        self.p.write("harness/tasks/a.py", extra)
        self.assertEqual(0, self.p.run("sync")[0])
        self.assertEqual("todo", self.p.status("T-A-03"))
        self.p.write("harness/tasks/a.py", DATA)
        self.assertEqual(0, self.p.run("sync")[0])
        self.assertEqual("not-applicable", self.p.status("T-A-03"))


class Blocking(unittest.TestCase):
    def tearDown(self):
        self.p.close()

    def test_unarmed_phase_and_missing_checks_block_start(self):
        self.p = Project(DATA.replace('"armed": True', '"armed": False'))
        self.p.run("init"); self.p.commit("s")
        code, out = self.p.run("start", "T-A-01")
        self.assertEqual(1, code)
        self.assertIn("armed=False", out)

        self.p.close()
        self.p = Project(DATA.replace('C("two exists", doc("docs/two.md"))', 'C("two exists")'))
        self.p.run("init"); self.p.commit("s")
        code, out = self.p.run("start", "T-A-01")
        self.assertEqual(1, code)
        self.assertIn("1 tiêu chí chưa có check", out)
        self.assertEqual(1, self.p.run("missing", "--scope", "A")[0])

    def test_running_task_blocks_another_that_shares_files(self):
        data = DATA.replace('deps=["T-A-01"], new=["docs/two.md"]', 'new=["docs/**"]')
        self.p = Project(data)
        self.p.run("init"); self.p.commit("s")
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.p.commit("s")
        code, out = self.p.run("start", "T-A-02")
        self.assertEqual(1, code)
        self.assertIn("đụng file", out)

    def test_broken_task_data_stops_every_command(self):
        self.p = Project(DATA.replace('deps=["T-A-01"]', 'deps=["T-A-99"]'))
        code, out = self.p.run("init")
        self.assertEqual(1, code)
        self.assertIn("T-A-99", out)

    def test_later_phase_waits_for_the_earlier_phase_and_its_gate_report(self):
        second = '''
from dsl import T, C, doc, manual
PHASE = {"key": "B", "order": 2, "name": "Phase B", "goal": "g", "gate": "x", "armed": True, "after": ["A"]}
TASKS = [T("T-B-01", "b one", "B", 1, "S", new=["docs/b.md"], work="w", criteria=[C("c", doc("docs/b.md"))]),
         T("T-B-GATE", "gate", "B", 2, "S", gate=True, work="w", criteria=[C("ok", manual("gate", "n"))])]
'''
        self.p = Project(extra={"harness/tasks/b.py": second})
        self.p.run("init"); self.p.commit("s")
        code, out = self.p.run("start", "T-B-01")
        self.assertEqual(1, code)
        self.assertIn("phase trước A", out)


class RulesAndReports(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.run("init")

    def tearDown(self):
        self.p.close()

    def test_lessons_get_codes_and_only_enforced_ones_become_rules(self):
        a = rules.add(self.p.harness, "T-A-01", "C-SCOPE", "scope", "sym | with pipe", "cause", "do this")
        b = rules.add(self.p.harness, "T-A-01", "-", "note", "sym", "cause", "just a note")
        c = rules.add(self.p.harness, "T-A-01", "C-COMPILE", "compile", "sym", "cause", "(giải quyết ở T-A-01)")
        self.assertEqual(("L-0001", "L-0002", "L-0003"), (a, b, c))
        self.assertEqual([], rules.lint(rules.read(self.p.harness)))
        self.assertEqual(1, rules.gen(self.p.harness))
        with open(os.path.join(self.p.harness, "rules.gen.md"), encoding="utf8") as f:
            text = f.read()
        self.assertIn("L-0001 [C-SCOPE]", text)
        self.assertNotIn("L-0002", text)

    def test_task_list_and_big_picture_cover_every_task(self):
        h = self.p.harness_obj()
        md = report.tasks_md(h)
        for tid in ("T-A-01", "T-A-02", "T-A-GATE"):
            self.assertIn(f"### {tid}", md)
        self.assertIn("người duyệt xác nhận (`look`)", md)
        status = report.status_md(h)
        self.assertIn("0/3 task đã tích hợp", status)
        self.assertIn("T-A-01 [S] first", status, "what can start now")

    def test_prompt_carries_scope_checks_and_rules(self):
        rules.add(self.p.harness, "T-A-01", "C-SCOPE", "scope", "s", "c", "stay in scope")
        rules.gen(self.p.harness)
        import shutil
        shutil.copy(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prompts", "task.md.tmpl"),
                    os.path.join(self.p.harness, "prompts", "task.md.tmpl"))
        h = self.p.harness_obj()
        text = report.prompt(h, h.ids["T-A-01"])
        for part in ("T-A-01", "`docs/one.md`", "stay in scope", "harness/results/T-A-01.md", "{{"):
            (self.assertNotIn if part == "{{" else self.assertIn)(part, text)


if __name__ == "__main__":
    unittest.main()
