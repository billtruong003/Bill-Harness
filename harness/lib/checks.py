"""Check implementations. Exit codes: 0 pass, 1 fail (the task's problem), 2 error (the harness or the
environment's problem), 3 waiting for a person. A Ctx caches expensive runs within one post/audit."""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET

import approvals
import project
from globs import match_any, norm
from tasks import FORBIDDEN, allowed_paths
import tasks as T

PASS, FAIL, ERROR, PENDING = 0, 1, 2, 3
RESULT_SECTIONS = ["đã làm", "kiểm tra", "lệch", "chưa xong"]


class CheckError(Exception):
    """The check itself could not run (missing tool, server down, Unity locked)."""


def result(cid, code, summary, detail=None):
    return {"id": cid, "exit": code, "summary": summary, "detail": detail or []}


class Ctx:
    def __init__(self, root, harness, cfg, logdir, sh=None):
        self.root, self.harness, self.cfg, self.logdir = root, harness, cfg, logdir
        self.cache = {}
        self.sh = sh or _sh
        self.audit_phase = None      # set by the machine: phase -> (exit, summary, detail)
        self.batch = False           # --batch: never use the open Editor for Unity runs
        self.finished_scopes = {}    # set by the machine: finished task id -> allowed paths
        self.known_red = {}          # set by the machine: test name -> the escalated task whose own check it fails
        os.makedirs(logdir, exist_ok=True)

    def abs(self, rel):
        return os.path.join(self.root, norm(rel))

    def tool(self, key):
        return os.path.expandvars(self.cfg[key])

    def log(self, name):
        return os.path.join(self.logdir, name)

    def memo(self, key, fn):
        if key not in self.cache:
            self.cache[key] = fn()
        return self.cache[key]


def _sh(cmd, cwd=None, timeout=3600, env=None):
    merged = dict(os.environ)
    # L-0026: dotnet build (also inside `spacetime publish`) leaves reusable MSBuild nodes holding the redirected
    # output pipe, so a parent reading the output to the end waits for ever.
    merged["MSBUILDDISABLENODEREUSE"] = "1"
    merged.update(env or {})
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf8", errors="replace",
                           timeout=timeout, env=merged)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except FileNotFoundError as e:
        raise CheckError(f"không chạy được {cmd[0]}: {e}")
    except subprocess.TimeoutExpired:
        raise CheckError(f"quá {timeout} giây: {' '.join(map(str, cmd[:4]))}")


def _slug(text):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text)[:60]


# ---------------------------------------------------------------- environment

def server_up(ctx):
    def probe():
        try:
            with urllib.request.urlopen(ctx.cfg["server_uri"].rstrip("/") + "/v1/ping", timeout=3) as r:
                return r.status == 200
        except Exception:
            return False
    return ctx.memo("server_up", probe)


def require_server(ctx):
    if not server_up(ctx):
        raise CheckError(f"server local không trả lời ở {ctx.cfg['server_uri']} (chạy: harness/run.ps1 server start)")


def unity_busy(ctx):
    """Unity allows one instance per project."""
    if not os.path.exists(ctx.abs("Temp/UnityLockfile")):
        return False
    code, out = ctx.sh(["tasklist", "/FI", "IMAGENAME eq Unity.exe", "/NH"])
    return "Unity.exe" in out


def unity_free(ctx):
    """an Editor may stay open on the project for quick test runs (Unity Pipeline). A batch run
    needs the project to itself: the open Editor is closed (nothing unsaved: it only runs tests) and opened again
    when the task's checks are done (reopen_editor)."""
    if not unity_busy(ctx):
        return
    cli = ctx.cfg.get("unity_cli")
    if not cli:
        raise CheckError("Unity đang mở project này; đóng Editor rồi chạy lại")
    ctx.sh([os.path.expandvars(cli), "close", ctx.root, "--timeout", "60", "--force", "--no-banner"], timeout=180)
    for _ in range(60):
        if not unity_busy(ctx):
            ctx.reopen_editor = True
            return
        time.sleep(2)
    raise CheckError("Unity đang mở project này và không đóng được")


def reopen_editor(ctx):
    if getattr(ctx, "reopen_editor", False) and ctx.cfg.get("unity_cli"):
        ctx.reopen_editor = False
        args = [os.path.expandvars(ctx.cfg["unity_cli"]), "open", ctx.root, "--no-banner"]
        if ctx.cfg.get("unity_headless"):   # Editor không cửa sổ, chờ tới lúc sẵn sàng
            args += ["--batchmode", "--until-ready", "--timeout", "600"]
        ctx.sh(args, timeout=700 if ctx.cfg.get("unity_headless") else 300)


# ---------------------------------------------------------------- Unity

def parse_nunit(xml_path):
    """{fullname: result} for every test case in an NUnit 3 result file."""
    cases = {}
    for case in ET.parse(xml_path).getroot().iter("test-case"):
        cases[case.get("fullname", "")] = case.get("result", "")
    return cases


def parse_nunit_messages(xml_path):
    """{fullname: first lines of the failure message} for the cases that did not pass."""
    out = {}
    for case in ET.parse(xml_path).getroot().iter("test-case"):
        if case.get("result") in ("Passed", "Skipped", "Ignored"):
            continue
        m = case.find(".//message")
        text = " ".join((m.text or "").split()) if m is not None else ""
        out[case.get("fullname", "")] = text[:300]
    return out


def find_cases(cases, name):
    """Cases matching 'Method' or 'Class.Method', including parameterised variants. Bill 01/12: a bare class name
    ('LookAtPlayerTests') stands for every test in that class (tasks name classes, not each test)."""
    pat = re.compile(r"(^|\.)" + re.escape(name) + r"(\(|$)")
    whole = re.compile(r"(^|\.)" + re.escape(name) + r"\.[^.(]+(\(|$)")
    return {k: v for k, v in cases.items() if pat.search(k) or whole.search(k)}


def unity_run_tests(ctx, platform, assembly, category=None, names=None):
    key = ("unity", platform, assembly, category, tuple(names or ()))

    def run():
        # One result and log file per distinct run: an audit makes many runs of the same assembly and category with
        # different tests, and they used to overwrite each other (27/11: no log left to say why a run was red).
        tag = _slug(f"{platform}_{assembly}_{category or 'all'}")
        if names:
            tag += "_" + hashlib.sha1("|".join(names).encode()).hexdigest()[:8]
        xml, log = ctx.log(tag + ".xml"), ctx.log(tag + ".log")
        group = "(" + "|".join(re.escape(n) for n in names) + ")" if names else None
        live = live_wanted(ctx, assembly, category) or (bool(names) and bool(ctx.cfg.get("live_named")))
        if live:
            live_again(ctx)
        if live and live_ready(ctx):
            got = live_run_tests(ctx, platform, assembly, category, group, xml, log)
            if got is not None:
                return live_second_look(ctx, got, platform, assembly, category, xml, log)
        cmd = [ctx.tool("unity"), "-batchmode", "-projectPath", ctx.root, "-runTests", "-testPlatform", platform,
               "-assemblyNames", assembly, "-testResults", xml, "-logFile", log]
        if category:
            cmd += ["-testCategory", category]
        if group:
            cmd += ["-testFilter", group]
        # Unity sometimes leaves without results and without a compile error (27/11, three runs of one audit: the
        # project was still held by the Unity before it). Once more, after the project is free again.
        for attempt in (1, 2):
            unity_free(ctx)
            if os.path.exists(xml):
                os.remove(xml)
            run_unity(ctx, cmd, xml, timeout=2400)
            if os.path.exists(xml):
                return {"compile_errors": [], "cases": parse_nunit(xml), "messages": parse_nunit_messages(xml), "how": "batch"}
            errors = compile_errors(log)
            if errors:
                return {"compile_errors": errors, "cases": {}, "messages": {}, "how": "batch"}
            if attempt == 1:
                keep = log[:-4] + ".try1.log"
                if os.path.exists(log):
                    os.replace(log, keep)
                wait_unity_gone(ctx)
        raise CheckError(f"Unity không ghi kết quả test, hai lượt ({os.path.basename(log)})")
    return ctx.memo(key, run)


def wait_unity_gone(ctx, seconds=120):
    """After a batch run: until no Unity holds the project (a killed or slow-to-leave Unity blocks the next one)."""
    if ctx.sh is not _sh:
        return
    end = time.time() + seconds
    while time.time() < end and unity_busy(ctx):
        time.sleep(3)


# ---------------------------------------------------------------- Unity, in the Editor that is already open

def _cli(ctx, *args, timeout=120):
    return ctx.sh([os.path.expandvars(ctx.cfg["unity_cli"])] + list(args) + ["--project-path", ctx.root, "--no-banner"], timeout=timeout)


def live_wanted(ctx, assembly, category):
    """Which runs go to the open Editor (config live_tests: categories and assemblies). Measured 27/11:
    - Network runs are real time against the Photon cloud and want a real frame rate: in the open Editor they start
      in seconds; started as a second Unity without graphics they took minutes to start, three runs of one audit left
      no results and the 16-player test read 2.6% jerky frames against 0.4 to 1.7% in the Editor.
    - The big offline suite stays a Unity of its own: 370 tests in 163 s there, 757 s in the Editor (it draws every
      frame), and two tests that look at what is drawn fail beside the Editor's own views.
    - The same 370 tests ran both ways (the filter is the same), 368 with the same result."""
    live = ctx.cfg.get("live_tests") or {}
    if live is True:
        return True
    return bool(live) and (category in live.get("categories", []) or assembly in live.get("assemblies", []))


def live_ready(ctx):
    """a task's checks run in the Editor that is open on the project (seconds to start, a window, so the
    frame rate and Recorder clips are as on a real machine), not in a second Unity started for every check. Used when
    config live_tests is on, --batch was not asked for, and an Editor answers as ready."""
    if ctx.batch or not ctx.cfg.get("live_tests") or not ctx.cfg.get("unity_cli"):
        return False

    def probe():
        try:
            code, out = _cli(ctx, "status", "--format", "json", timeout=60)
            data = json.loads(out[out.index("{"):])
            return any(i.get("state") == "ready" for i in (data.get("data") or {}).get("instances", []))
        except (CheckError, ValueError):
            return False
    return ctx.memo(("live_ready",), probe)


def live_again(ctx):
    """An earlier batch run of these same checks closed the open Editor (unity_free), and it used to stay closed to
    the end: every network run after it went to a Unity without a window, where timing tests are flaky and the second
    look does not apply (27/11, SURVIVE gate: the offline tests of T-SURVIVE-01 ran first, the network tests of the
    five other tasks then all ran in batch, and one that passes 5 of 5 in the Editor turned the gate red twice).
    Opened again here, waited for, and given its settling time once more."""
    if not getattr(ctx, "reopen_editor", False) or ctx.batch or not ctx.cfg.get("live_tests") or not ctx.cfg.get("unity_cli"):
        return
    wait_unity_gone(ctx)
    reopen_editor(ctx)
    try:
        _cli(ctx, "status", "--until-ready", "--timeout", "900", timeout=1000)
    except CheckError:
        pass
    ctx.cache.pop(("live_ready",), None)
    ctx.cache.pop(("live_settled",), None)
    ctx.cache.pop(("live_compile",), None)


def live_compile(ctx):
    """Has the open Editor take in every changed file and compile. Returns the compile errors (empty: clean)."""
    def run():
        code, out = _cli(ctx, "recompile", "--format", "json", "--timeout", "900", timeout=1000)
        with open(ctx.log("live_compile.json"), "w", encoding="utf8") as f:
            f.write(out)
        errors = []
        try:
            data = json.loads(out[out.index("{"):])
        except ValueError:
            raise CheckError("Editor đang mở không trả lời recompile: " + out[-200:])
        d = data.get("data") or {}
        for e in d.get("errors") or []:
            errors.append(e.get("raw") or f"{e.get('file')}({e.get('line')},{e.get('column')}): error {e.get('code')}: {e.get('message')}")
        if not errors and (d.get("compilationFailed") or d.get("failed")):
            errors = ["Editor báo biên dịch hỏng (không kèm dòng lỗi)"]
        if not errors and data.get("success") is not True:
            raise CheckError("recompile trong Editor đang mở hỏng: " + "; ".join(str(e.get("message", "")) for e in data.get("errors", []))[:300])
        _cli(ctx, "status", "--until-ready", "--timeout", "300", timeout=360)
        return sorted(set(errors))[:20]
    return ctx.memo(("live_compile",), run)


def _runner(ctx):
    """The Editor class that runs tests for the harness in the open Editor (config live_tests.runner)."""
    live = ctx.cfg.get("live_tests")
    return (live.get("runner") if isinstance(live, dict) else None) or "HarnessKit.EditorTools.HarnessTests"


def _cs(text):
    return '@"' + (text or "").replace('"', '""') + '"'


def live_run_tests(ctx, platform, assembly, category, group, xml, log, timeout=2400):
    """The same run as the command line makes (HarnessTests.cs builds the same filter and writes the same NUnit file),
    in the open Editor. Returns the run, or None when the Editor could not take it (the caller then starts Unity)."""
    try:
        errors = live_compile(ctx)
    except CheckError:
        return None
    if errors:
        return {"compile_errors": errors, "cases": {}, "messages": {}, "how": "live"}
    # For a minute or two after a recompile the Editor is still busy in the background, and timing tests read that as
    # a bad network (27/11, NetSoakTests.JitterAdaptsDelay: right after a recompile 2 runs of 2 red, 4.1% jerky frames
    # and a calm delay of 316 ms; after waiting 2 minutes 4 of 4 green). Network runs wait for it once per post.
    if category == "Network":
        ctx.memo(("live_settled",), lambda: _sleep(ctx, ctx.cfg.get("live_settle_seconds", 120)) or True)
    for stale in (xml, xml + ".tmp"):
        if os.path.exists(stale):
            os.remove(stale)
    call = ("return " + _runner(ctx) + ".Run(" +
            ", ".join(_cs(x) for x in (platform, assembly, category, group, xml.replace("\\", "/"), log.replace("\\", "/"))) + ");")
    answer = ""
    for attempt in (1, 2):
        try:
            code, answer = _cli(ctx, "command", "script", "eval", "--caller", "plugin", "--skill", "unity-cli", "--timeout", "120", call, timeout=180)
        except CheckError:
            return None
        if "started" in answer:
            break
        if attempt == 1 and ("busy" in answer or "playing" in answer):
            _cli(ctx, "command", "script", "eval", "--caller", "plugin", "--skill", "unity-cli",
                 "return " + _runner(ctx) + ".Reset();", timeout=120)
            _sleep(ctx, 5)
            continue
        return None
    if "started" not in answer:
        return None
    if not live_wait(ctx, xml, timeout):
        try:
            _cli(ctx, "command", "script", "eval", "--caller", "plugin", "--skill", "unity-cli",
                 "return " + _runner(ctx) + ".Reset();", timeout=120)
        except CheckError:
            pass
        raise CheckError(f"quá {timeout} giây hoặc Editor tắt giữa chừng: test trong Editor đang mở ({os.path.basename(log)})")
    return {"compile_errors": [], "cases": parse_nunit(xml), "messages": parse_nunit_messages(xml), "how": "live"}


def live_second_look(ctx, run, platform, assembly, category, xml, log):
    """Network tests measure timing on a machine that also does other things (27/11: the Editor stalled 0.2 to 0.5 s
    now and then while other programs took four of twelve cores; each gate audit went red on a different timing test,
    each green when run again). A network test that fails is run once more on its own; it counts as passed only if
    that run passes, and the verdict names it (run["retried"]), so a test that needs it often is seen. Not when more
    than live_retry_max tests failed at once: that is not noise."""
    limit = ctx.cfg.get("live_retry_max", 3)
    failed = sorted(k for k, v in run["cases"].items() if v == "Failed")
    run["retried"] = {}
    if category != "Network" or not failed or len(failed) > limit:
        return run
    xml2, log2 = xml[:-4] + ".again.xml", log[:-4] + ".again.log"
    group = "^(" + "|".join(re.escape(n) for n in failed) + ")$"
    # Right after a run the Editor is still leaving Play mode and answers "playing" (27/11, SURVIVE gate: the second
    # look never started, and a test that passes 5 of 5 on its own turned the gate red). Wait and ask again.
    again = None
    for pause in ctx.cfg.get("live_retry_waits", [5, 20, 40]):
        _sleep(ctx, pause)
        try:
            again = live_run_tests(ctx, platform, assembly, category, group, xml2, log2)
        except CheckError:
            return run
        if again is not None:
            break
    if again is None:
        for name in failed:
            run["messages"][name] = (run["messages"].get(name, "") + " [chạy lại không khởi động được: Editor bận]").strip()
        return run
    if again["compile_errors"]:
        return run
    for name in failed:
        if again["cases"].get(name) == "Passed":
            run["cases"][name] = "Passed"
            run["retried"][name] = run["messages"].pop(name, "")
    if run["retried"]:
        with open(os.path.join(ctx.harness, "logs", "flaky.jsonl"), "a", encoding="utf8") as f:
            for name, msg in run["retried"].items():
                f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "test": name, "first": msg}, ensure_ascii=False) + "\n")
    return run


def _sleep(ctx, seconds):
    if ctx.sh is _sh:
        time.sleep(seconds)


def live_wait(ctx, xml, timeout):
    """Until the Editor has written the result file. False: time is up, or the Editor is gone."""
    if ctx.sh is not _sh:          # tests replace sh: the file is there or it is not
        return os.path.exists(xml)
    start, checked = time.time(), time.time()
    while time.time() - start < timeout:
        if os.path.exists(xml):
            return True
        time.sleep(2)
        if time.time() - checked > 60:
            checked = time.time()
            if not unity_busy(ctx):
                return os.path.exists(xml)
    return False


def run_unity(ctx, cmd, xml, timeout):
    """Runs a batch Unity test run. Unity sometimes hangs on its way out after writing the results (26/11: 75 min):
    once the result file has stood still for `hang_after_results` seconds, the process is killed."""
    if ctx.sh is not _sh:          # tests replace sh
        return ctx.sh(cmd, timeout=timeout)
    grace = ctx.cfg.get("hang_after_results", 90)
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    start, seen = time.time(), None
    while p.poll() is None:
        time.sleep(3)
        if time.time() - start > timeout:
            p.kill()
            raise CheckError(f"quá {timeout} giây: Unity chạy test")
        if os.path.exists(xml):
            stamp = (os.path.getsize(xml), os.path.getmtime(xml))
            if seen and seen[0] == stamp and time.time() - seen[1] > grace:
                p.kill()
                break
            if not seen or seen[0] != stamp:
                seen = (stamp, time.time())
    return p.returncode, ""


def compile_errors(log_path):
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf8", errors="replace") as f:
        return sorted({line.strip() for line in f if "error CS" in line})[:20]


def names_verdict(cid, cases, names, what, known=None, other_red_log=None, strict=False):
    if not names:
        bad = sorted(k for k, v in cases.items() if v != "Passed")
        if not cases:
            return result(cid, FAIL, f"{what}: không có test nào chạy")
        if bad:
            return result(cid, FAIL, f"{what}: {len(bad)}/{len(cases)} test không đạt", bad[:20])
        return result(cid, PASS, f"{what}: {len(cases)}/{len(cases)} đạt")
    missing, failed, passed, mine = [], [], 0, set()
    for name in names:
        found = find_cases(cases, name)
        mine.update(found)
        if not found:
            missing.append(name)
        elif any(v != "Passed" for v in found.values()):
            failed.append(name)
        else:
            passed += 1
    # The whole group ran: a test outside this criterion that broke in the same run is a regression too
    # (lesson L-0019: RemotePlayerTests went red under T-N3-11 and the named check still passed).
    others = sorted(k for k, v in cases.items() if k not in mine and v not in ("Passed", "Skipped", "Ignored", "Inconclusive"))
    # A test an escalated task already failed on its own check, and which waits for the reviewer there, is not this task's
    # regression: it is named in the verdict and does not turn this check red. Only that task's own failing tests,
    # as its last post listed them; anything else that breaks still counts.
    waiting = {}
    for name, owner in (known or {}).items():
        for k in find_cases(cases, name):
            if k in others:
                waiting[k] = owner
    others = [k for k in others if k not in waiting]
    note = [f"đỏ đã biết, không tính cho task này: {k} (thuộc {t}, đang kẹt chờ người duyệt)" for k, t in sorted(waiting.items())]
    # A test outside this criterion that broke in the same run is reported and logged (harness/logs/other_red.md) for a
    # fix of its own, but does not turn the task red: one unrelated flaky test cost a task three posts and 40 minutes
    # (Animals Survival, 01/12). Whole-suite checks (no names: C-REGRESS, gates) still fail on anything.
    # other_red_log=None with strict=True keeps the old rule (config "other_red": "fail").
    if strict and others:
        detail = ([f"chưa có test: {n}" for n in missing] + [f"không đạt: {n}" for n in failed] +
                  [f"test khác cùng lần chạy không đạt: {n}" for n in others[:10]] + note)
        return result(cid, FAIL, f"{what}: {passed}/{len(names)} đạt, {len(others)} test khác đỏ", detail)
    warn = [f"cảnh báo, test khác cùng lần chạy không đạt (ghi vào harness/logs/other_red.md, không tính cho task): {n}" for n in others[:10]]
    if others and other_red_log:
        other_red_log(others)
    if missing or failed:
        detail = ([f"chưa có test: {n}" for n in missing] + [f"không đạt: {n}" for n in failed] + warn + note)
        return result(cid, FAIL, f"{what}: {passed}/{len(names)} đạt", detail)
    return result(cid, PASS, f"{what}: {passed}/{len(names)} đạt" + (f", {len(others)} test khác đỏ (cảnh báo)" if others else "") +
                  (f", {len(waiting)} test đỏ đã biết của task đang kẹt" if waiting else ""), warn + note)


def check_unity_test(ctx, task, chk):
    cid = f"C-UNITY[{chk['assembly']}]"
    if chk.get("server"):
        require_server(ctx)
    # a network run takes the task's own tests and a small smoke set, not the whole Network
    # category (12 min, 8 of them the soak tests, which gates run).
    names = None
    if chk.get("category") == "Network" and chk["names"]:
        names = list(chk["names"]) + list(ctx.cfg.get("network_smoke", []))
    elif chk["names"] and not task.get("gate") and not str(task.get("id", "")).endswith("GATE") and ctx.cfg.get("task_tests_only"):
        # Bill 01/12 (tasks too slow): an offline check runs only this task's tests, all of its checks on the same
        # assembly and category in one run (the whole offline suite took a batch Unity, closing and reopening the
        # Editor, for every post). The gates still run the whole suite.
        same = [n for c in task.get("criteria", []) for k in c.get("checks", [])
                if k.get("kind") == "unity_test" and k.get("platform") == chk["platform"] and k.get("assembly") == chk["assembly"]
                and k.get("category") == chk.get("category") for n in k.get("names", [])]
        names = sorted(set(same))
    run = unity_run_tests(ctx, chk["platform"], chk["assembly"], chk.get("category"), names)
    if run["compile_errors"]:
        return result(cid, FAIL, "lỗi biên dịch Unity", run["compile_errors"])
    known = {n: t for n, t in ctx.known_red.items() if t != task["id"]}
    r = names_verdict(cid, run["cases"], chk["names"], f"{chk['platform']} {chk['assembly']}", known,
                      other_red_log=lambda others: log_other_red(ctx, task, others, run.get("messages", {})),
                      strict=ctx.cfg.get("other_red") == "fail")
    if r["exit"] == FAIL:
        # Why: the failure messages go into the verdict, so a red run explains itself without its log.
        r["detail"] += [f"  {n.split('.')[-1]}: {m}" for n, m in sorted(run.get("messages", {}).items()) if m][:10]
    if run.get("retried"):
        r["summary"] += f", {len(run['retried'])} test chạy lại mới đạt"
        r["detail"] += [f"chạy lại mới đạt: {n.split('.')[-2]}.{n.split('.')[-1]}: {m}" for n, m in sorted(run["retried"].items())]
    return r


def log_other_red(ctx, task, others, messages):
    """Tests outside the task that went red in its run: one line each, for a task of their own later."""
    path = os.path.join(ctx.harness, "logs", "other_red.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M")
    with open(path, "a", encoding="utf8") as f:
        for n in others:
            f.write(f"- {stamp} {task.get('id')}: {n}: {messages.get(n, '')}\n")


def check_compile(ctx, task, chk=None):
    """Passes for free when a Unity test run in this invocation already compiled the project."""
    cid = "C-COMPILE"
    ran = [v for k, v in ctx.cache.items() if isinstance(k, tuple) and k[0] == "unity"]
    if ran:
        errs = [e for r in ran for e in r["compile_errors"]]
        return result(cid, FAIL if errs else PASS, "lỗi biên dịch Unity" if errs else "Unity biên dịch sạch (qua lần chạy test)", errs)

    def run():
        if live_ready(ctx):
            try:
                return 0, live_compile(ctx)
            except CheckError:
                pass
        unity_free(ctx)
        log = ctx.log("compile.log")
        code, _ = ctx.sh([ctx.tool("unity"), "-batchmode", "-quit", "-projectPath", ctx.root, "-logFile", log], timeout=1800)
        return code, compile_errors(log)
    code, errs = ctx.memo(("compile",), run)
    if errs or code != 0:
        return result(cid, FAIL, "lỗi biên dịch Unity", errs or [f"Unity thoát {code}"])
    return result(cid, PASS, "Unity biên dịch sạch")


def check_regress(ctx, task, chk=None):
    """The existing gameplay suite must not lose or break a test."""
    cid = "C-REGRESS"
    reg = ctx.cfg["regression"]
    base_file = os.path.join(ctx.harness, "baseline", "suite.json")
    if not os.path.exists(base_file):
        raise CheckError("thiếu baseline/suite.json (chạy: harness/run.ps1 baseline)")
    with open(base_file, encoding="utf8") as f:
        baseline = json.load(f)["tests"]
    run = unity_run_tests(ctx, reg["platform"], reg["assembly"], reg.get("category"))
    if run["compile_errors"]:
        return result(cid, FAIL, "lỗi biên dịch Unity", run["compile_errors"])
    cases = run["cases"]
    gone = [n for n in baseline if n not in cases]
    broken = [n for n in baseline if cases.get(n) not in (None, "Passed")]
    if gone or broken:
        return result(cid, FAIL, f"bộ test cũ: mất {len(gone)}, hỏng {len(broken)}",
                      [f"mất: {n}" for n in gone] + [f"hỏng: {n}" for n in broken])
    return result(cid, PASS, f"bộ test cũ: {len(baseline)}/{len(baseline)} đạt")


# ---------------------------------------------------------------- dotnet and server

def parse_trx(trx_path):
    cases = {}
    for el in ET.parse(trx_path).getroot().iter():
        if el.tag.endswith("UnitTestResult"):
            cases[el.get("testName", "")] = "Passed" if el.get("outcome") == "Passed" else el.get("outcome", "")
    return cases


def check_dotnet_test(ctx, task, chk):
    cid = f"C-DOTNET[{os.path.basename(norm(chk['project']))}]"
    if chk.get("server"):
        require_server(ctx)
    project = ctx.abs(chk["project"])
    if not os.path.exists(project):
        return result(cid, FAIL, f"chưa có project test {chk['project']}")

    filt = chk.get("filter")
    stem = _slug("dotnet_" + chk["project"] + ("_" + hashlib.sha1(filt.encode()).hexdigest()[:8] if filt else ""))

    def run():
        trx = ctx.log(stem + ".trx")
        if os.path.exists(trx):
            os.remove(trx)
        cmd = ["dotnet", "test", project, "--nologo", "--logger", f"trx;LogFileName={trx}"]
        if filt:
            cmd += ["--filter", filt]
        code, out = ctx.sh(cmd, timeout=chk.get("timeout", 1800))
        with open(ctx.log(stem + ".log"), "w", encoding="utf8") as f:
            f.write(out)
        if not os.path.exists(trx):
            return {"build_failed": [l.strip() for l in out.splitlines() if " error " in l][:20] or [f"dotnet test thoát {code}"], "cases": {}}
        return {"build_failed": [], "cases": parse_trx(trx)}
    run_ = ctx.memo(("dotnet", norm(chk["project"]), filt), run)
    if run_["build_failed"]:
        return result(cid, FAIL, "project test không build được", run_["build_failed"])
    return names_verdict(cid, run_["cases"], chk["names"], f"dotnet {chk['project']}",
                         other_red_log=lambda others: log_other_red(ctx, task, others, {}), strict=ctx.cfg.get("other_red") == "fail")


def build_module(ctx, module):
    def run():
        code, out = ctx.sh([ctx.tool("spacetime"), "build", "--module-path", ctx.abs(module)], cwd=ctx.abs(module),
                           timeout=1800, env={"NO_COLOR": "1"})
        with open(ctx.log(_slug("build_" + module) + ".log"), "w", encoding="utf8") as f:
            f.write(out)
        wasm = sorted(glob.glob(os.path.join(ctx.abs(module), "bin", "**", "publish", "*.wasm"), recursive=True),
                      key=os.path.getmtime)
        errors = sorted({l.strip() for l in out.splitlines() if ": error " in l})[:20]
        return {"code": code, "errors": errors, "wasm": wasm[-1] if wasm and code == 0 else None}
    return ctx.memo(("module", norm(module)), run)


def check_server_build(ctx, task, chk):
    cid = "C-SERVER-BUILD"
    b = build_module(ctx, chk["module"])
    if b["code"] != 0 or not b["wasm"]:
        return result(cid, FAIL, "module server không build được", b["errors"] or [f"spacetime build thoát {b['code']}"])
    return result(cid, PASS, f"module server build được ({os.path.getsize(b['wasm']) // 1024} KB)")


def _read_norm(path):
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        return f.read().replace("\r\n", "\n")


def check_bindings(ctx, task, chk):
    """The committed C# bindings must be what the current module generates."""
    cid = "C-BINDINGS"
    b = build_module(ctx, chk["module"])
    if not b["wasm"]:
        return result(cid, FAIL, "không so được bindings vì module không build", b["errors"])
    tmp = tempfile.mkdtemp(prefix="harness-gen-")
    try:
        code, out = ctx.sh([ctx.tool("spacetime"), "generate", "--lang", "csharp", "--bin-path", b["wasm"], "--out-dir", tmp,
                            "--namespace", chk["namespace"], "--no-config", "--yes"], cwd=ctx.abs(chk["module"]),
                           env={"NO_COLOR": "1"})
        if code != 0:
            raise CheckError("spacetime generate hỏng: " + out[-300:])
        fresh = {os.path.relpath(p, tmp).replace("\\", "/"): p for p in glob.glob(os.path.join(tmp, "**", "*.cs"), recursive=True)}
        have_dir = ctx.abs(chk["out"])
        have = {os.path.relpath(p, have_dir).replace("\\", "/"): p for p in glob.glob(os.path.join(have_dir, "**", "*.cs"), recursive=True)}
        diff = [f"thiếu: {r}" for r in sorted(set(fresh) - set(have))]
        diff += [f"thừa: {r}" for r in sorted(set(have) - set(fresh))]
        diff += [f"khác: {r}" for r in sorted(set(fresh) & set(have)) if _read_norm(fresh[r]) != _read_norm(have[r])]
        if diff:
            return result(cid, FAIL, f"bindings lệch module ({len(diff)} file); sinh lại bindings", diff[:20])
        return result(cid, PASS, f"bindings khớp module ({len(fresh)} file)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_bots(ctx, task, chk):
    cid = f"C-BOTS[{chk['threshold']}]"
    require_server(ctx)
    with open(os.path.join(ctx.harness, "thresholds.json"), encoding="utf8") as f:
        limits = json.load(f).get("bots", {}).get(chk["threshold"])
    if not limits:
        raise CheckError(f"thresholds.json thiếu bots.{chk['threshold']}")
    dll = ctx.abs(ctx.cfg["bots_dll"])
    if not os.path.exists(dll):
        raise CheckError("BotSwarm chưa build (dotnet build -c Release Server/Tools/BotSwarm)")
    csv = ctx.log(_slug("bots_" + chk["threshold"]) + ".csv")
    cmd = ["dotnet", dll, "--csv", csv, "--data", ctx.abs(ctx.cfg["server_data"])]
    for k, v in chk["args"].items():
        cmd += ["--" + k.replace("_", "-"), str(v)]
    code, out = ctx.sh(cmd, timeout=1800)
    if code != 0 or not os.path.exists(csv):
        raise CheckError("BotSwarm hỏng: " + out[-300:])
    with open(csv, encoding="utf8") as f:
        rows = [l.strip().split(",") for l in f if l.strip()]
    head, body = rows[0], [list(map(float, r)) for r in rows[1:]][4:]
    if not body:
        raise CheckError("BotSwarm chạy quá ngắn để đo")
    col = {name: [r[i] for r in body] for i, name in enumerate(head)}
    avg = {name: sum(v) / len(v) for name, v in col.items()}
    measured = {
        "poses_per_bot": avg.get("posesPerBot", 0), "server_cpu_pct": avg.get("serverCpuPct", 0),
        "rtt_ms": avg.get("rttMs", -1), "alloc_kb_per_bot": avg.get("allocKBPerBot", 0),
        "disk_mb_per_min": (col["dataMB"][-1] - col["dataMB"][0]) / max(1, len(body) - 1) * 60 if "dataMB" in col else 0,
    }
    bad = []
    for key, limit in limits.items():
        if key.startswith("_"):
            continue    # notes such as _source
        kind, _, metric = key.partition("_")
        value = measured.get(metric)
        if value is None:
            raise CheckError(f"ngưỡng {key}: không có số đo {metric}")
        if (kind == "min" and value < limit) or (kind == "max" and value > limit):
            bad.append(f"{metric} = {value:.1f}, ngưỡng {kind} {limit}")
    summary = ", ".join(f"{k} {v:.1f}" for k, v in measured.items())
    return result(cid, FAIL if bad else PASS, summary, bad)


# ---------------------------------------------------------------- documents and people

def check_doc(ctx, task, chk):
    cid = f"C-DOC[{os.path.basename(norm(chk['path']))}]"
    full = ctx.abs(chk["path"])
    if not os.path.isfile(full):
        return result(cid, FAIL, f"chưa có {chk['path']}")
    text = _read_norm(full).lower()
    lacking = [c for c in chk["contains"] if c.lower() not in text]
    if lacking:
        return result(cid, FAIL, f"{chk['path']} thiếu {len(lacking)} mục", lacking)
    return result(cid, PASS, f"{chk['path']} đủ mục")


def clip_seconds(ctx, path):
    """Video length in seconds by ffprobe; None when ffprobe is missing."""
    probe = shutil.which("ffprobe")
    if not probe:
        return None
    code, out = ctx.sh([probe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path])
    try:
        return float(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return 0.0


def check_clip(ctx, task, chk):
    """A recorded clip of the feature in action: newest file matching the glob, long enough,
    and (when the task's start commit is known) made after the task started."""
    cid = f"C-CLIP[{task['id']}]"
    files = sorted(glob.glob(ctx.abs(chk["path"])), key=os.path.getmtime)
    if not files:
        return result(cid, FAIL, f"chưa có clip {chk['path']}", [chk.get("note", "")])
    newest = files[-1]
    since = getattr(ctx, "started_at", None)
    if since and os.path.getmtime(newest) < since:
        return result(cid, FAIL, f"clip {os.path.basename(newest)} cũ hơn lúc bắt đầu task, quay lại")
    secs = clip_seconds(ctx, newest)
    if secs is None:
        raise CheckError("không có ffprobe để đo độ dài clip")
    if secs < chk["min_seconds"]:
        return result(cid, FAIL, f"clip {os.path.basename(newest)} dài {secs:.0f} s, cần ≥ {chk['min_seconds']} s")
    return result(cid, PASS, f"clip {os.path.relpath(newest, ctx.root)} dài {secs:.0f} s",
                  [chk.get("note", "")] if chk.get("note") else None)


def check_manual(ctx, task, chk):
    cid = f"C-MANUAL[{chk['key']}]"
    who_ok = project.get(ctx.cfg, "reviewer")
    items, reason = approvals.load(ctx.root, ctx.harness, task["id"], reviewer=who_ok, trailer=project.get(ctx.cfg, "ai_trailer"))
    if chk["key"] in items:
        return result(cid, PASS, f"{who_ok} đã duyệt: {items[chk['key']]}")
    who = f"cần đo trên {project.get(ctx.cfg, 'device_name')} rồi {who_ok} duyệt" if chk.get("device") else f"chờ {who_ok} duyệt"
    return result(cid, PENDING, f"{who} ({reason or 'mục này chưa được duyệt'})", [chk["note"]])


def check_audit_phase(ctx, task, chk):
    cid = f"C-AUDIT[{chk['phase']}]"
    if ctx.audit_phase is None:
        raise CheckError("audit_phase chỉ chạy qua máy trạng thái")
    code, summary, detail = ctx.audit_phase(chk["phase"])
    return result(cid, code, summary, detail)


# ---------------------------------------------------------------- generic checks every task gets

COORDINATOR_PREFIX = "harness:"


TASK_SUBJECT = re.compile(r"^(T-[A-Z0-9]+-[A-Z0-9]+):")


def changed_files(ctx, base, own=None):
    """Files a task changed since it started: its commits plus the working tree.

    Commits whose subject starts with 'harness:' are the coordinator's own maintenance and are left out.
    So are files of a commit titled with another finished task's id, when they lie inside that task's scope
    (a fix that landed while this task was open); anything outside it still counts against this task."""
    def git(*args):
        code, out = ctx.sh(["git", "-C", ctx.root, "-c", "core.quotepath=false"] + list(args))
        if code != 0:
            raise CheckError("git hỏng: " + out[-200:])
        return out
    paths = set()
    log = git("log", "--name-only", "--format=@@%s", f"{base}..HEAD")
    skip, other, commit = False, None, []

    def close():
        # Another task's commit: its files inside its scope are its own, and so are their Unity .meta files
        # (X.meta next to X, Folder.meta for a new folder holding its files), as in scope_violations.
        if other is None:
            paths.update(commit)
            return
        own_files = [p for p in commit if match_any(p, other)]
        for p in commit:
            if p in own_files:
                continue
            if p.endswith(".meta") and (match_any(p[:-5], other) or any(o.startswith(p[:-5] + "/") for o in own_files)):
                continue
            paths.add(p)
    for line in log.splitlines():
        if line.startswith("@@"):
            close()
            commit = []
            subject = line[2:]
            skip = subject.lower().startswith(COORDINATOR_PREFIX)
            m = TASK_SUBJECT.match(subject)
            other = ctx.finished_scopes.get(m.group(1)) if m and m.group(1) != own else None
        elif line.strip() and not skip:
            commit.append(norm(line))
    close()
    for line in (git("diff", "--name-only", "HEAD") + "\n" + git("ls-files", "--others", "--exclude-standard")).splitlines():
        # git's own remarks come on the same pipe ("warning: in the working copy of ..., LF will be replaced by CRLF").
        if line.strip() and not line.startswith(("warning:", "hint:")):
            paths.add(norm(line))
    return sorted(paths)


def scope_violations(paths, task, approved=()):
    """approved: approval files that the reviewer committed; those are not the task's doing."""
    allowed = allowed_paths(task)
    ok = [p for p in paths if (match_any(p, allowed) and not match_any(p, FORBIDDEN)) or p in approved]
    bad = []
    for p in paths:
        if p in ok:
            continue
        if match_any(p, FORBIDDEN):
            bad.append(p + "  (cấm: chỉ harness hoặc người duyệt sửa)")
            continue
        if p.endswith(".meta"):
            stem = p[:-5]
            # Unity writes X.meta next to X, and Folder.meta for a new folder holding allowed files.
            if match_any(stem, allowed) or any(o.startswith(stem + "/") for o in ok):
                continue
        bad.append(p)
    return bad


def check_scope(ctx, task, base):
    cid = "C-SCOPE"
    paths = changed_files(ctx, base, task["id"])
    # Files a tool rewrites by itself whenever it loads them (Unity materials of some packs, editor settings, lock files
    # touched by an install) are no task's work: config "scope_ignore" (older name "scope_unity_rewrites").
    ignore = list(ctx.cfg.get("scope_ignore") or []) + list(ctx.cfg.get("scope_unity_rewrites") or [])
    ignored = [p for p in paths if ignore and match_any(p, ignore)]
    paths = [p for p in paths if p not in ignored]
    approved = {p for p in paths if match_any(p, ["harness/approvals/**"]) and approvals._provenance(ctx.root, p, project.get(ctx.cfg, "ai_trailer"))[0]}
    bad = scope_violations(paths, task, approved)
    if bad:
        return result(cid, FAIL, f"{len(bad)} file ngoài phạm vi của task", bad[:30])
    return result(cid, PASS, f"{len(paths)} file đổi, đều trong phạm vi" + (f" ({len(ignored)} file tự ghi lại, bỏ qua)" if ignored else ""), ignored[:10])


def check_result(ctx, task):
    cid = "C-RESULT"
    rel = f"harness/results/{task['id']}.md"
    full = ctx.abs(rel)
    if not os.path.isfile(full):
        return result(cid, FAIL, f"chưa có {rel}")
    heads = [l.lower() for l in _read_norm(full).splitlines() if l.startswith("#")]
    lacking = [s for s in RESULT_SECTIONS if not any(s in h for h in heads)]
    if lacking:
        return result(cid, FAIL, f"{rel} thiếu mục", [f"mục có chữ '{s}'" for s in lacking])
    return result(cid, PASS, f"{rel} đủ mục")


def check_env(ctx, task, chk):
    import bootstrap

    class Shim:
        cfg, root = ctx.cfg, ctx.root
    items = {"env": bootstrap.env_items, "server": bootstrap.server_items, "device": bootstrap.device_items}[chk["stage"]](Shim)
    bad = [f"{name} -> {fix}" for name, ok, fix in items if not ok]
    return result(f"C-ENV[{chk['stage']}]", FAIL if bad else PASS, f"môi trường {chk['stage']}: {len(items) - len(bad)}/{len(items)} đạt", bad)


def check_cmd(ctx, task, chk):
    """Any command: exit 0 passes, anything else fails. Covers every stack the other kinds do not (npm test,
    pytest, cargo test, go test, a lint, a script that measures something). The output tail goes into the verdict.
    chk: run (string for the shell, or a list), cwd (relative to the project root), timeout (s), name, expect (text
    that must appear in the output)."""
    name = chk.get("name") or (chk["run"] if isinstance(chk["run"], str) else " ".join(chk["run"]))
    cid = f"C-CMD[{name[:40]}]"
    run = chk["run"]
    if isinstance(run, str):
        run = ["cmd", "/c", run] if os.name == "nt" else ["sh", "-c", run]
    cwd = ctx.abs(chk.get("cwd") or ".")
    code, out = ctx.sh(run, cwd=cwd, timeout=chk.get("timeout", 1800))
    with open(ctx.log("cmd_" + _slug(name) + ".log"), "w", encoding="utf8") as f:
        f.write(out)
    tail = [l for l in out.strip().splitlines()[-15:]]
    if code != 0:
        return result(cid, FAIL, f"thoát {code}", tail)
    if chk.get("expect") and chk["expect"] not in out:
        return result(cid, FAIL, f"thoát 0 nhưng thiếu chữ '{chk['expect']}' trong output", tail)
    return result(cid, PASS, "thoát 0" + (f", có '{chk['expect']}'" if chk.get("expect") else ""))


def check_regress_kind(ctx, task, chk):
    return check_regress(ctx, task)


# ---------------------------------------------------------------- dispatch

KINDS = {
    "unity_test": check_unity_test, "dotnet_test": check_dotnet_test, "server_build": check_server_build,
    "bindings": check_bindings, "bots": check_bots, "doc": check_doc, "manual": check_manual,
    "audit_phase": check_audit_phase, "env": check_env, "regress": check_regress_kind,
    "clip": check_clip, "cmd": check_cmd,
}


def run_one(ctx, task, chk):
    fn = KINDS.get(chk["kind"])
    if fn is None:
        return result(f"C-?[{chk['kind']}]", ERROR, f"không có loại check '{chk['kind']}'")
    try:
        return fn(ctx, task, chk)
    except CheckError as e:
        return result(f"C-{chk['kind'].upper()}", ERROR, str(e))


def _touches(files, patterns):
    return any(match_any(f.replace("**", "x").replace("*", "x.cs"), patterns) or
               any(f.lower().startswith(norm(p).split("*")[0].lower()) for p in patterns) for f in files)


def generic_for(ctx, task):
    """Checks added to every task from the kind of files it owns.

    config "generic_checks": [{"name": "lint", "when": ["src/**/*.ts"], "check": {"kind": "cmd", "run": "npm run lint"}}]
    adds that check to every task whose files match "when". "compile" and "regress" name the Unity checks.
    The older keys unity_code / gameplay_code / server_code (Unity + SpacetimeDB adapter) still work."""
    files = task["owns"] + task["new"] + task.get("removes", [])
    out = []
    for g in ctx.cfg.get("generic_checks") or []:
        if not _touches(files, g.get("when") or []):
            continue
        chk = g.get("check") or {"kind": g.get("name")}
        if chk.get("kind") == "compile":
            out.append((g.get("name", "compile"), lambda: _guard("C-COMPILE", lambda: check_compile(ctx, task))))
        elif chk.get("kind") == "regress":
            out.append((g.get("name", "regress"), lambda: _guard("C-REGRESS", lambda: check_regress(ctx, task))))
        else:
            out.append((g.get("name", chk.get("kind")), lambda chk=chk: run_one(ctx, task, chk)))
    out += _unity_generic(ctx, task, files)
    return out


def _unity_generic(ctx, task, files):
    def touches(key):
        return bool(ctx.cfg.get(key)) and _touches(files, ctx.cfg[key])
    out = []
    if touches("server_code"):
        out += [("server_build", lambda: run_one(ctx, task, {"kind": "server_build", "module": ctx.cfg["module"]})),
                ("bindings", lambda: run_one(ctx, task, {"kind": "bindings", "module": ctx.cfg["module"],
                                                           **(ctx.cfg.get("bindings") or {})}))]
    if touches("unity_code") or touches("server_code"):
        # Server changes regenerate the bindings that Unity compiles, so they can break the client too.
        out.append(("compile", lambda: _guard("C-COMPILE", lambda: check_compile(ctx, task))))
    if touches("gameplay_code"):
        out.append(("regress", lambda: _guard("C-REGRESS", lambda: check_regress(ctx, task))))
    return out


def _guard(cid, fn):
    try:
        return fn()
    except CheckError as e:
        return result(cid, ERROR, str(e))


def run_task(ctx, task, base=None, with_scope=True):
    """All checks of a task. Returns a verdict dict."""
    rows = []
    if base and not getattr(ctx, "started_at", None):
        code, out = ctx.sh(["git", "log", "-1", "--format=%ct", base], cwd=ctx.root)
        ctx.started_at = float(out.strip()) if code == 0 and out.strip().isdigit() else None
    try:
        for i, crit in enumerate(task["criteria"]):
            if not crit["checks"]:
                rows.append({"criterion": i + 1, **result("MISSING", ERROR, "tiêu chí chưa có check")})
            for chk in crit["checks"]:
                rows.append({"criterion": i + 1, **run_one(ctx, task, chk)})
        # Unity-backed generic checks go after the task's own, so they can reuse its Unity runs.
        for _, fn in generic_for(ctx, task):
            rows.append({"criterion": 0, **fn()})
    finally:
        reopen_editor(ctx)
    if with_scope:
        rows.append({"criterion": 0, **_guard("C-SCOPE", lambda: check_scope(ctx, task, base))})
        rows.append({"criterion": 0, **_guard("C-RESULT", lambda: check_result(ctx, task))})
    exits = [r["exit"] for r in rows]
    overall = "red" if FAIL in exits or ERROR in exits else "pending-human" if PENDING in exits else "green"
    return {"task": task["id"], "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "overall": overall,
            "errors": [r["id"] for r in rows if r["exit"] == ERROR], "rows": rows}


def signature(chk):
    return hashlib.sha1(json.dumps(chk, sort_keys=True).encode()).hexdigest()[:10]
