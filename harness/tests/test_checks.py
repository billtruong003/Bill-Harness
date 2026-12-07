import json
import os
import shutil
import tempfile
import unittest

from tests.support import Project, CONFIG
import approvals
import checks
from dsl import C, T as Task, bots, doc, dt, manual, ut

NUNIT = '''<?xml version="1.0"?><test-run><test-suite><test-case fullname="A.B.Rooms.CreateJoinLeave" result="Passed"/>
<test-case fullname="A.B.Rooms.Full(20)" result="Passed"/><test-case fullname="A.B.Rooms.Full(21)" result="Failed"/>
<test-case fullname="A.B.Other.CreateJoinLeaveTwice" result="Passed"/></test-suite></test-run>'''
TRX = '''<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010"><Results>
<UnitTestResult testName="Rules.RateLimit.AllowsBurst" outcome="Passed"/><UnitTestResult testName="Rules.RateLimit.BlocksFlood" outcome="Failed"/>
</Results></TestRun>'''


class Fake:
    """Stands in for the shell: records commands and plays back what tools would write."""
    def __init__(self, on=None):
        self.calls, self.on = [], on or (lambda cmd, cwd: (0, ""))

    def __call__(self, cmd, cwd=None, timeout=0, env=None):
        self.calls.append(cmd)
        return self.on(cmd, cwd)


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="harness-chk-")
        self.harness = os.path.join(self.root, "harness")
        os.makedirs(os.path.join(self.harness, "approvals"))
        os.makedirs(os.path.join(self.harness, "baseline"))
        self.task = Task("T-A-01", "t", "A", 1, "S", owns=["Assets/Game/Old.cs"], new=["Assets/Net/**", "docs/one.md"], work="w", criteria=[])

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def ctx(self, sh=None):
        return checks.Ctx(self.root, self.harness, dict(CONFIG), os.path.join(self.root, "logs"), sh=sh or Fake())

    def put(self, rel, text):
        full = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf8") as f:
            f.write(text)
        return full


class Parsing(Base):
    def test_named_test_matches_whole_method_and_parameterised_cases(self):
        cases = checks.parse_nunit(self.put("r.xml", NUNIT))
        self.assertEqual(["A.B.Rooms.CreateJoinLeave"], sorted(checks.find_cases(cases, "CreateJoinLeave")))
        self.assertEqual(2, len(checks.find_cases(cases, "Rooms.Full")))
        self.assertEqual({}, checks.find_cases(cases, "Join"), "a prefix of a name is not that test")
        # Bill 01/12: a class name stands for every test in it.
        many = {"A.B.Cls.One": "Passed", "A.B.Cls.Two(3)": "Failed", "A.B.Other.One": "Passed", "A.B.ClsX.One": "Passed"}
        self.assertEqual(["A.B.Cls.One", "A.B.Cls.Two(3)"], sorted(checks.find_cases(many, "Cls")))
        self.assertEqual(checks.FAIL, checks.names_verdict("X", many, ["Cls"], "w")["exit"], "one of the class failed")

    def test_verdict_separates_missing_failed_and_passed(self):
        cases = checks.parse_nunit(self.put("r.xml", NUNIT))
        r = checks.names_verdict("X", cases, ["CreateJoinLeave", "Rooms.Full", "NotWritten"], "w")
        self.assertEqual(checks.FAIL, r["exit"])
        self.assertIn("chưa có test: NotWritten", r["detail"])
        self.assertIn("không đạt: Rooms.Full", r["detail"])
        r = checks.names_verdict("X", cases, ["CreateJoinLeave"], "w")
        # Bill 01/12: another test of the same run that failed is a warning (and logged), not this check's red.
        self.assertEqual(checks.PASS, r["exit"], "the named test passed; another test of the same run failed: a warning")
        self.assertTrue(any("cảnh báo" in d and "test khác cùng lần chạy" in d and "Rooms.Full" in d for d in r["detail"]), r["detail"])
        logged = []
        checks.names_verdict("X", cases, ["CreateJoinLeave"], "w", other_red_log=logged.extend)
        self.assertTrue(any("Rooms.Full" in n for n in logged), "and handed to the log")
        self.assertEqual(checks.PASS, checks.names_verdict("X", {"A.Ok": "Passed", "A.Later": "Skipped"}, ["Ok"], "w")["exit"])

    def test_known_red_of_an_escalated_task_is_named_not_counted(self):
        cases = {"T.LabPerfTests.DrawCallsUnder150": "Failed", "T.Hub.Ok": "Passed", "T.Other.Broke": "Failed"}
        known = {"LabPerfTests.DrawCallsUnder150": "T-LAB-22"}
        r = checks.names_verdict("X", {k: v for k, v in cases.items() if "Broke" not in k}, ["Hub.Ok"], "w", known)
        self.assertEqual(checks.PASS, r["exit"])
        self.assertTrue(any("T-LAB-22" in d for d in r["detail"]))
        # Anything else that breaks is a warning (Bill 01/12), and without the list the escalated one is too.
        r = checks.names_verdict("X", cases, ["Hub.Ok"], "w", known)
        self.assertEqual(checks.PASS, r["exit"]); self.assertTrue(any("cảnh báo" in d and "Other.Broke" in d for d in r["detail"]))
        r = checks.names_verdict("X", {k: v for k, v in cases.items() if "Broke" not in k}, ["Hub.Ok"], "w")
        self.assertEqual(checks.PASS, r["exit"]); self.assertTrue(any("cảnh báo" in d and "DrawCallsUnder150" in d for d in r["detail"]))
        # The task's own named test is never excused by the list.
        self.assertEqual(checks.FAIL, checks.names_verdict("X", cases, ["LabPerfTests.DrawCallsUnder150"], "w", known)["exit"])

    def test_whole_assembly_fails_when_nothing_ran_or_anything_failed(self):
        self.assertEqual(checks.FAIL, checks.names_verdict("X", {}, [], "w")["exit"])
        self.assertEqual(checks.FAIL, checks.names_verdict("X", {"a": "Passed", "b": "Failed"}, [], "w")["exit"])
        self.assertEqual(checks.PASS, checks.names_verdict("X", {"a": "Passed"}, [], "w")["exit"])

    def test_trx(self):
        cases = checks.parse_trx(self.put("r.trx", TRX))
        self.assertEqual("Passed", cases["Rules.RateLimit.AllowsBurst"])
        self.assertNotEqual("Passed", cases["Rules.RateLimit.BlocksFlood"])


class UnityChecks(Base):
    def unity(self, xml=None, log=""):
        def on(cmd, cwd):
            if "-runTests" in cmd:
                if xml:
                    with open(cmd[cmd.index("-testResults") + 1], "w", encoding="utf8") as f:
                        f.write(xml)
                with open(cmd[cmd.index("-logFile") + 1], "w", encoding="utf8") as f:
                    f.write(log)
            return 0, ""
        return Fake(on)

    def test_one_unity_run_serves_every_check_on_the_same_assembly(self):
        sh = self.unity(NUNIT)
        ctx = self.ctx(sh)
        a = checks.run_one(ctx, self.task, ut("Net.Tests", "CreateJoinLeave"))
        b = checks.run_one(ctx, self.task, ut("Net.Tests", "Rooms.Full"))
        self.assertEqual((checks.PASS, checks.FAIL), (a["exit"], b["exit"]))   # a: its test passed (Rooms.Full(21) in the same run: a warning); b: its own test failed
        self.assertTrue(any("Rooms.Full" in d for d in a["detail"]), a["detail"])
        self.assertEqual(1, sum(1 for c in sh.calls if "-runTests" in c))

    def test_compile_errors_are_the_tasks_failure_not_a_harness_error(self):
        ctx = self.ctx(self.unity(None, "Assets/X.cs(3,5): error CS0103: nope\n"))
        r = checks.run_one(ctx, self.task, ut("Net.Tests", "CreateJoinLeave"))
        self.assertEqual(checks.FAIL, r["exit"])
        self.assertIn("error CS0103", r["detail"][0])
        self.assertEqual(checks.FAIL, checks.check_compile(ctx, self.task)["exit"], "compile check reuses that run")

    def test_no_result_file_and_no_compile_error_is_a_harness_error(self):
        r = checks.run_one(self.ctx(self.unity(None, "crash")), self.task, ut("Net.Tests", "X"))
        self.assertEqual(checks.ERROR, r["exit"])

    def test_open_editor_blocks_unity_checks(self):
        self.put("Temp/UnityLockfile", "")
        r = checks.run_one(self.ctx(Fake(lambda cmd, cwd: (0, "Unity.exe  123 Console"))), self.task, ut("Net.Tests", "X"))
        self.assertEqual(checks.ERROR, r["exit"])
        self.assertIn("đóng Editor", r["summary"])

    def test_network_run_takes_the_tasks_tests_and_the_smoke_set_only(self):
        sh = self.unity(NUNIT)
        ctx = self.ctx(sh)
        ctx.cfg["network_smoke"] = ["A.B.Rooms.CreateJoinLeave"]
        checks.run_one(ctx, self.task, ut("Net.Tests", "Rooms.Full", category="Network"))
        cmd = next(c for c in sh.calls if "-runTests" in c)
        flt = cmd[cmd.index("-testFilter") + 1]
        self.assertIn("Rooms\.Full", flt)
        self.assertIn("A\.B\.Rooms\.CreateJoinLeave", flt)
        sh2 = self.unity(NUNIT)
        checks.run_one(self.ctx(sh2), self.task, ut("Net.Tests", "Rooms.Full"))
        self.assertNotIn("-testFilter", next(c for c in sh2.calls if "-runTests" in c), "offline runs keep the whole group")

    def test_open_editor_with_the_cli_is_closed_for_the_run_and_opened_again(self):
        self.put("Temp/UnityLockfile", "")
        state = {"open": True}
        def on(cmd, cwd):
            if cmd[0] == "tasklist":
                return 0, "Unity.exe  123 Console" if state["open"] else ""
            if "close" in cmd:
                state["open"] = False
            if "-runTests" in cmd:
                with open(cmd[cmd.index("-testResults") + 1], "w", encoding="utf8") as f:
                    f.write(NUNIT)
            return 0, ""
        sh = Fake(on)
        ctx = self.ctx(sh)
        ctx.cfg["unity_cli"] = "unity"
        task = Task("T-A-02", "t", "A", 1, "S", owns=[], new=[], work="w", criteria=[C("c", ut("Net.Tests", "CreateJoinLeave"))])
        checks.run_task(ctx, task, with_scope=False)
        kinds = [("close" if "close" in c else "open" if "open" in c else "run" if "-runTests" in c else None) for c in sh.calls]
        kinds = [k for k in kinds if k]
        self.assertEqual(["close", "run", "open"], kinds)

    # ---- runs in the Editor that is already open (live_tests)

    def live(self, ready=True, answer="started", xml=NUNIT, compile_out='{"success": true, "data": {"errors": []}}'):
        def on(cmd, cwd):
            if cmd[0] == "unity":
                if "status" in cmd:
                    return 0, '{"data": {"instances": [{"state": "%s"}]}}' % ("ready" if ready else "starting")
                if "recompile" in cmd:
                    return 0, compile_out
                code = next((x for x in cmd if "HarnessTests." in x), "")
                if "HarnessTests.Run" in code:
                    if answer == "started" and xml:
                        path = code.split('@"')[5].split('"')[0]
                        with open(path, "w", encoding="utf8") as f:
                            f.write(xml)
                    return 0, answer
                return 0, ""
            if "-runTests" in cmd:
                with open(cmd[cmd.index("-testResults") + 1], "w", encoding="utf8") as f:
                    f.write(NUNIT)
            return 0, ""
        sh = Fake(on)
        ctx = self.ctx(sh)
        ctx.cfg["unity_cli"] = "unity"
        ctx.cfg["live_tests"] = {"categories": ["Network"], "assemblies": ["Reg.Tests"]}
        return sh, ctx

    def test_network_run_goes_to_the_open_editor_with_the_same_filter(self):
        sh, ctx = self.live()
        r = checks.run_one(ctx, self.task, ut("Net.Tests", "CreateJoinLeave", category="Network"))
        self.assertEqual(checks.PASS, r["exit"], "Rooms.Full(21) failed in the same run: a warning, not red (Bill 01/12)")
        self.assertFalse(any("-runTests" in c for c in sh.calls), "no second Unity")
        call = next(x for c in sh.calls for x in c if "HarnessTests.Run" in x)
        self.assertIn('@"PlayMode", @"Net.Tests", @"Network", @"(CreateJoinLeave)"', call)
        self.assertEqual(1, sum(1 for c in sh.calls if "recompile" in c), "compiled first, once")
        self.assertEqual(checks.PASS, checks.check_compile(ctx, self.task)["exit"])

    def test_offline_suite_and_batch_flag_keep_their_own_unity(self):
        sh, ctx = self.live()
        checks.run_one(ctx, self.task, ut("Net.Tests", "CreateJoinLeave"))
        self.assertTrue(any("-runTests" in c for c in sh.calls), "an offline run is not in live_tests")
        sh, ctx = self.live()
        ctx.batch = True
        checks.run_one(ctx, self.task, ut("Net.Tests", "CreateJoinLeave", category="Network"))
        self.assertTrue(any("-runTests" in c for c in sh.calls))
        self.assertFalse(any("eval" in c for c in sh.calls))

    def test_editor_not_ready_or_not_taking_the_run_falls_back_to_batch(self):
        for kw in ({"ready": False}, {"answer": "compiling"}):
            sh, ctx = self.live(**kw)
            r = checks.run_one(ctx, self.task, ut("Net.Tests", "Other.CreateJoinLeaveTwice", category="Network"))
            self.assertTrue(any("-runTests" in c for c in sh.calls), kw)
            self.assertNotEqual(checks.ERROR, r["exit"], kw)

    def test_compile_errors_in_the_open_editor_fail_the_task(self):
        out = json.dumps({"success": False, "data": {"compilationFailed": True, "errors": [{"raw": "Assets/X.cs(3,5): error CS0103: nope"}]}})
        sh, ctx = self.live(compile_out=out)
        r = checks.run_one(ctx, self.task, ut("Net.Tests", "CreateJoinLeave", category="Network"))
        self.assertEqual(checks.FAIL, r["exit"])
        self.assertIn("error CS0103", r["detail"][0])
        self.assertFalse(any("eval" in c or "-runTests" in c for c in sh.calls), "nothing runs on code that does not compile")

    def test_live_run_that_never_writes_results_is_a_harness_error(self):
        sh, ctx = self.live(xml=None)
        r = checks.run_one(ctx, self.task, ut("Net.Tests", "X", category="Network"))
        self.assertEqual(checks.ERROR, r["exit"])
        self.assertTrue(any("HarnessTests.Reset" in x for c in sh.calls for x in c), "the Editor is told to give the run up")

    def test_failed_network_test_gets_one_more_run_and_the_verdict_says_so(self):
        os.makedirs(os.path.join(self.harness, "logs"), exist_ok=True)
        ok = NUNIT.replace('result="Failed"', 'result="Passed"')
        n = {"runs": 0}
        def on(cmd, cwd):
            if cmd[0] == "unity":
                if "status" in cmd:
                    return 0, '{"data": {"instances": [{"state": "ready"}]}}'
                if "recompile" in cmd:
                    return 0, '{"success": true, "data": {"errors": []}}'
                code = next((x for x in cmd if "HarnessTests.Run" in x), "")
                if code:
                    n["runs"] += 1
                    with open(code.split('@"')[5].split('"')[0], "w", encoding="utf8") as f:
                        f.write(NUNIT if n["runs"] == 1 else (ok if self.second_ok else NUNIT))
                    return 0, "started"
            return 0, ""
        for self.second_ok, want in ((True, checks.PASS), (False, checks.FAIL)):
            n["runs"] = 0
            ctx = self.ctx(Fake(on))
            ctx.cfg["unity_cli"] = "unity"
            ctx.cfg["live_tests"] = {"categories": ["Network"]}
            r = checks.run_one(ctx, self.task, ut("Net.Tests", "Rooms.Full", category="Network"))
            self.assertEqual(want, r["exit"], r)
            self.assertEqual(2, n["runs"], "one more run, no more")
            self.assertEqual(self.second_ok, "chạy lại mới đạt" in r["summary"])

    def test_second_look_waits_for_an_editor_still_leaving_play_mode(self):
        os.makedirs(os.path.join(self.harness, "logs"), exist_ok=True)
        ok = NUNIT.replace('result="Failed"', 'result="Passed"')
        n = {"asked": 0}
        def on(cmd, cwd):
            if cmd[0] == "unity":
                if "status" in cmd:
                    return 0, '{"data": {"instances": [{"state": "ready"}]}}'
                if "recompile" in cmd:
                    return 0, '{"success": true, "data": {"errors": []}}'
                code = next((x for x in cmd if "HarnessTests.Run" in x), "")
                if code:
                    n["asked"] += 1
                    if n["asked"] in (2, 3):          # the second look's first try: still playing, twice
                        return 0, "playing"
                    with open(code.split('@"')[5].split('"')[0], "w", encoding="utf8") as f:
                        f.write(NUNIT if n["asked"] == 1 else ok)
                    return 0, "started"
            return 0, ""
        ctx = self.ctx(Fake(on))
        ctx.cfg["unity_cli"] = "unity"
        ctx.cfg["live_tests"] = {"categories": ["Network"]}
        r = checks.run_one(ctx, self.task, ut("Net.Tests", "Rooms.Full", category="Network"))
        self.assertEqual(checks.PASS, r["exit"], r)
        self.assertEqual(4, n["asked"], "asked again after the Editor said it was still playing")
        self.assertIn("chạy lại mới đạt", r["summary"])

    def test_editor_closed_by_a_batch_run_is_opened_again_for_the_next_network_run(self):
        sh, ctx = self.live()
        ctx.reopen_editor = True            # as unity_free leaves it after closing the Editor for a batch run
        ctx.cache[("live_ready",)] = False  # asked while it was closed
        r = checks.run_one(ctx, self.task, ut("Net.Tests", "CreateJoinLeave", category="Network"))
        calls = [" ".join(c) for c in sh.calls]
        opened = next(i for i, c in enumerate(calls) if " open " in c)
        ran = next(i for i, c in enumerate(calls) if "HarnessTests.Run" in c)
        self.assertLess(opened, ran, "opened first, then the run goes to it")
        self.assertTrue(any("--until-ready" in c for c in calls[opened:ran]), "and waited for")
        self.assertFalse(any("-runTests" in c for c in calls), "no Unity without a window for a network run")
        self.assertFalse(ctx.reopen_editor)
        self.assertNotEqual(checks.ERROR, r["exit"])

    def test_runs_with_different_tests_keep_separate_logs(self):
        sh = self.unity(NUNIT)
        ctx = self.ctx(sh)
        checks.run_one(ctx, self.task, ut("Net.Tests", "Rooms.Full", category="Network"))
        checks.run_one(ctx, self.task, ut("Net.Tests", "CreateJoinLeave", category="Network"))
        logs = {c[c.index("-testResults") + 1] for c in sh.calls if "-runTests" in c}
        self.assertEqual(2, len(logs))

    def test_batch_run_without_results_is_tried_once_more(self):
        n = {"runs": 0}
        def on(cmd, cwd):
            if "-runTests" in cmd:
                n["runs"] += 1
                if n["runs"] == 2:
                    with open(cmd[cmd.index("-testResults") + 1], "w", encoding="utf8") as f:
                        f.write(NUNIT)
            return 0, ""
        r = checks.run_one(self.ctx(Fake(on)), self.task, ut("Net.Tests", "Other.CreateJoinLeaveTwice"))
        self.assertEqual(2, n["runs"])
        self.assertNotEqual(checks.ERROR, r["exit"])

    def test_failure_message_is_in_the_verdict(self):
        xml = NUNIT.replace('<test-case fullname="A.B.Rooms.Full(21)" result="Failed"/>',
                            '<test-case fullname="A.B.Rooms.Full(21)" result="Failed"><failure><message>room took 21</message></failure></test-case>')
        r = checks.run_one(self.ctx(self.unity(xml)), self.task, ut("Net.Tests", "Rooms.Full"))
        self.assertTrue(any("room took 21" in d for d in r["detail"]), r["detail"])

    def test_git_warnings_are_not_changed_files(self):
        def on(cmd, cwd):
            if "diff" in cmd:
                return 0, "docs/one.md\nwarning: in the working copy of 'docs/one.md', LF will be replaced by CRLF the next time Git touches it\n"
            return 0, ""
        self.assertEqual(["docs/one.md"], checks.changed_files(self.ctx(Fake(on)), "abc"))

    def test_server_tests_need_the_server(self):
        r = checks.run_one(self.ctx(), self.task, ut("Net.Tests", "X", server=True))
        self.assertEqual(checks.ERROR, r["exit"])
        self.assertIn("server", r["summary"])

    def test_regression_suite_reports_lost_and_broken_tests(self):
        self.put("harness/baseline/suite.json", json.dumps({"tests": ["A.B.Rooms.CreateJoinLeave", "A.B.Rooms.Full(21)", "A.Gone"]}))
        r = checks.check_regress(self.ctx(self.unity(NUNIT)), self.task)
        self.assertEqual(checks.FAIL, r["exit"])
        self.assertIn("mất: A.Gone", r["detail"])
        self.assertIn("hỏng: A.B.Rooms.Full(21)", r["detail"])


class OtherChecks(Base):
    def test_dotnet_test_missing_project_fails_and_results_are_read(self):
        self.assertEqual(checks.FAIL, checks.run_one(self.ctx(), self.task, dt("Server/Tests/X", "A"))["exit"])
        self.put("Server/Tests/X/X.csproj", "")

        def on(cmd, cwd):
            if cmd[:2] == ["dotnet", "test"]:
                path = [c for c in cmd if c.startswith("trx;")][0].split("=", 1)[1]
                with open(path, "w", encoding="utf8") as f:
                    f.write(TRX)
            return 0, ""
        ctx = self.ctx(Fake(on))
        burst = checks.run_one(ctx, self.task, dt("Server/Tests/X/X.csproj", "AllowsBurst"))
        self.assertEqual(checks.PASS, burst["exit"], "AllowsBurst passed; BlocksFlood failed in the same run: a warning (Bill 01/12)")
        self.assertTrue(any("BlocksFlood" in d for d in burst["detail"]), burst["detail"])
        self.assertEqual(checks.FAIL, checks.run_one(ctx, self.task, dt("Server/Tests/X/X.csproj", "BlocksFlood"))["exit"])

    def test_doc_finds_dotfiles_at_the_project_root(self):
        self.put(".gitignore", "/Library/" + chr(10))
        self.assertEqual(checks.PASS, checks.run_one(self.ctx(), self.task, doc(".gitignore", "/Library/"))["exit"])

    def test_doc_needs_the_file_and_its_headings(self):
        self.assertEqual(checks.FAIL, checks.run_one(self.ctx(), self.task, doc("docs/one.md"))["exit"])
        self.put("docs/one.md", "# One\n## Kết quả\n")
        self.assertEqual(checks.PASS, checks.run_one(self.ctx(), self.task, doc("docs/one.md", "kết quả"))["exit"])
        self.assertEqual(checks.FAIL, checks.run_one(self.ctx(), self.task, doc("docs/one.md", "Rủi ro"))["exit"])

    def test_result_file_needs_all_four_sections(self):
        self.assertEqual(checks.FAIL, checks.check_result(self.ctx(), self.task)["exit"])
        self.put("harness/results/T-A-01.md", "## Đã làm\n## Kiểm tra\n## Chưa xong\n")
        r = checks.check_result(self.ctx(), self.task)
        self.assertEqual(checks.FAIL, r["exit"])
        self.assertIn("lệch", r["detail"][0])
        self.put("harness/results/T-A-01.md", "## Đã làm\n## Kiểm tra\n## Chỗ lệch\n## Việc chưa xong\n")
        self.assertEqual(checks.PASS, checks.check_result(self.ctx(), self.task)["exit"])

    def test_scope_allows_own_files_metas_results_and_generated_code_only(self):
        import tasks
        self.addCleanup(lambda: tasks.EXTRA_ALLOWED.clear())
        tasks.EXTRA_ALLOWED[:] = ["Assets/_Project/Net/Generated/**"]   # config always_allowed
        paths = ["Assets/Game/Old.cs", "Assets/Net/Rooms/Room.cs", "Assets/Net/Rooms/Room.cs.meta", "Assets/Net.meta",
                 "Assets/Net/Rooms.meta", "harness/results/T-A-01.md", "harness/state.json", "Assets/_Project/Net/Generated/X.g.cs"]
        self.assertEqual([], checks.scope_violations(paths, self.task))
        bad = checks.scope_violations(["Assets/Game/Other.cs", "Assets/Game/Other.cs.meta", "ProjectSettings/ProjectSettings.asset",
                                        "harness/results/T-A-02.md"], self.task)
        self.assertEqual(4, len(bad))

    def test_scope_never_allows_harness_internals_or_approvals(self):
        task = Task("T-A-01", "t", "A", 1, "S", new=["harness/**"], work="w", criteria=[])
        bad = checks.scope_violations(["harness/approvals/T-A-01.json", "harness/thresholds.json", "harness/lib/checks.py",
                                        "harness/tasks/a.py", "harness/baseline/suite.json"], task)
        self.assertEqual(5, len(bad))
        self.assertTrue(all("cấm" in b for b in bad))

    def test_bots_compare_measurements_with_thresholds(self):
        self.put("bots.dll", "")
        self.put("harness/thresholds.json", json.dumps({"bots": {"room20": {"_source": "where the numbers come from", "min_poses_per_bot": 350, "max_server_cpu_pct": 30}}}))
        rows = ["t,connected,posesPerBot,kbPerBot,rowsPerBot,serverCpuPct,dataMB,rttMs,allocKBPerBot"] + [f"{i},20,380,19,20,{cpu},{10 + i},5,700" for i, cpu in enumerate([90, 90, 90, 90, 20, 22, 18, 20])]

        def on(cmd, cwd):
            if "--csv" in cmd:
                with open(cmd[cmd.index("--csv") + 1], "w", encoding="utf8") as f:
                    f.write("\n".join(rows))
            return 0, ""
        ctx = self.ctx(Fake(on))
        ctx.cache["server_up"] = True
        r = checks.run_one(ctx, self.task, bots("room20", bots=20, mode="B"))
        self.assertEqual(checks.PASS, r["exit"], r)
        self.assertIn("--bots", [c for c in ctx.sh.calls if "--csv" in c][0])
        self.put("harness/thresholds.json", json.dumps({"bots": {"room20": {"max_server_cpu_pct": 10}}}))
        self.assertEqual(checks.FAIL, checks.run_one(ctx, self.task, bots("room20", bots=20))["exit"])
        self.assertEqual(checks.ERROR, checks.run_one(ctx, self.task, bots("nope"))["exit"], "unknown threshold is a harness error")

    def test_criterion_without_check_and_unknown_kind_make_the_task_red(self):
        task = Task("T-A-01", "t", "A", 1, "S", work="w", criteria=[C("no check"), C("odd", {"kind": "nope"})])
        v = checks.run_task(self.ctx(), task, with_scope=False)
        self.assertEqual("red", v["overall"])
        self.assertEqual(["MISSING", "C-?[nope]"], v["errors"])


class Approvals(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.task = Task("T-A-02", "t", "A", 1, "S", work="w", criteria=[])

    def tearDown(self):
        self.p.close()

    def state(self, key="look"):
        ctx = checks.Ctx(self.p.root, self.p.harness, dict(CONFIG), os.path.join(self.p.root, "logs"))
        return checks.run_one(ctx, self.task, manual(key, "note"))["exit"]

    def test_pending_until_bill_commits_an_approval(self):
        self.assertEqual(checks.PENDING, self.state())
        self.p.approve("T-A-02", ["look"], commit=False)
        self.assertEqual(checks.PENDING, self.state(), "uncommitted approval does not count")
        self.p.commit("approve")
        self.assertEqual(checks.PASS, self.state())
        self.assertEqual(checks.PENDING, self.state("other"), "only the approved key")

    def test_reviewer_must_be_bill(self):
        self.p.approve("T-A-02", ["look"], reviewer="BillTheDev")
        self.assertEqual(checks.PENDING, self.state())

    def test_commit_with_ai_coauthor_voids_the_approval(self):
        self.p.approve("T-A-02", ["look"], trailer="Co-Authored-By: Claude <noreply@anthropic.com>")
        self.assertEqual(checks.PENDING, self.state())
        items, reason = approvals.load(self.p.root, self.p.harness, "T-A-02", reviewer="Bill")
        self.assertEqual({}, items)
        self.assertIn("AI", reason)

    def test_edited_after_commit_does_not_count(self):
        self.p.approve("T-A-02", ["look"])
        self.p.approve("T-A-02", ["look", "more"], commit=False)
        self.assertEqual(checks.PENDING, self.state())

    def test_empty_note_or_bad_date_does_not_count(self):
        self.p.write("harness/approvals/T-A-02.json", json.dumps({"reviewer": "Bill", "date": "18/11/2026", "items": {"look": {"note": "ok"}}}))
        self.p.commit("a")
        self.assertEqual(checks.PENDING, self.state())
        self.p.write("harness/approvals/T-A-02.json", json.dumps({"reviewer": "Bill", "date": "2026-11-18", "items": {"look": {"note": " "}}}))
        self.p.commit("b")
        self.assertEqual(checks.PENDING, self.state())


if __name__ == "__main__":
    unittest.main()


class Clips(Base):
    def chk(self):
        from dsl import clip
        return clip("Captures/Tasks/T-A-01/*.mp4", 20)

    def test_missing_clip_fails(self):
        self.assertEqual(checks.FAIL, checks.check_clip(self.ctx(), self.task, self.chk())["exit"])

    def test_short_clip_fails_long_clip_passes(self):
        self.put("Captures/Tasks/T-A-01/a.mp4", "x")
        orig = checks.clip_seconds
        try:
            checks.clip_seconds = lambda ctx, p: 5.0
            self.assertEqual(checks.FAIL, checks.check_clip(self.ctx(), self.task, self.chk())["exit"])
            checks.clip_seconds = lambda ctx, p: 30.0
            self.assertEqual(checks.PASS, checks.check_clip(self.ctx(), self.task, self.chk())["exit"])
        finally:
            checks.clip_seconds = orig

    def test_clip_older_than_task_start_fails(self):
        full = self.put("Captures/Tasks/T-A-01/a.mp4", "x")
        os.utime(full, (1000, 1000))
        ctx = self.ctx()
        ctx.started_at = 2000
        orig = checks.clip_seconds
        try:
            checks.clip_seconds = lambda ctx, p: 30.0
            self.assertEqual(checks.FAIL, checks.check_clip(ctx, self.task, self.chk())["exit"])
        finally:
            checks.clip_seconds = orig
