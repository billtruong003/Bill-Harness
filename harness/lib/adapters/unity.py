"""Unity & .NET test adapter: batch/live Editor runs, compile, regression baseline, .meta rules."""
import hashlib
import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET

from adapters import Adapter
from globs import match_any, norm, touches_patterns
from models import CheckError, ERROR, FAIL, PASS, make_result
from state import now, write_json


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text)[:60]


def _default_sh_is_active(ctx) -> bool:
    import checks
    return ctx.sh is checks._sh


def _sleep(ctx, seconds: float) -> None:
    if _default_sh_is_active(ctx):
        time.sleep(seconds)


# ---------------------------------------------------------------- Editor lifecycle

def unity_busy(ctx) -> bool:
    """True when a Unity Editor process holds the project lockfile."""
    if not os.path.exists(ctx.abs("Temp/UnityLockfile")):
        return False
    if os.name == "nt":
        _, out = ctx.sh(["tasklist", "/FI", "IMAGENAME eq Unity.exe", "/NH"])
        return "Unity.exe" in out
    _, out = ctx.sh(["pgrep", "-x", "Unity"])
    return bool(out.strip())


def wait_unity_gone(ctx, seconds: int = 120) -> None:
    if not _default_sh_is_active(ctx):
        return
    deadline = time.time() + seconds
    while time.time() < deadline and unity_busy(ctx):
        time.sleep(3)


def unity_free(ctx) -> None:
    """Closes an open Unity Editor via unity_cli before a batch run, marking it for reopen."""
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


def reopen_editor(ctx) -> None:
    if not getattr(ctx, "reopen_editor", False) or not ctx.cfg.get("unity_cli"):
        return
    ctx.reopen_editor = False
    args = [os.path.expandvars(ctx.cfg["unity_cli"]), "open", ctx.root, "--no-banner"]
    headless = bool(ctx.cfg.get("unity_headless"))
    if headless:
        args += ["--batchmode", "--until-ready", "--timeout", "600"]
    ctx.sh(args, timeout=700 if headless else 300)


# ---------------------------------------------------------------- Result parsers

def parse_nunit(xml_path: str) -> dict[str, str]:
    cases: dict[str, str] = {}
    for case in ET.parse(xml_path).getroot().iter("test-case"):
        cases[case.get("fullname", "")] = case.get("result", "")
    return cases


def parse_nunit_messages(xml_path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for case in ET.parse(xml_path).getroot().iter("test-case"):
        if case.get("result") in ("Passed", "Skipped", "Ignored"):
            continue
        msg = case.find(".//message")
        text = " ".join((msg.text or "").split()) if msg is not None else ""
        out[case.get("fullname", "")] = text[:300]
    return out


def parse_trx(trx_path: str) -> dict[str, str]:
    cases: dict[str, str] = {}
    for el in ET.parse(trx_path).getroot().iter():
        if el.tag.endswith("UnitTestResult"):
            outcome = el.get("outcome", "")
            cases[el.get("testName", "")] = "Passed" if outcome == "Passed" else outcome
    return cases


def find_cases(cases: dict[str, str], name: str) -> dict[str, str]:
    """Matches Method, Class.Method (including parameterised variants), or bare Class."""
    exact = re.compile(r"(^|\.)" + re.escape(name) + r"(\(|$)")
    whole_class = re.compile(r"(^|\.)" + re.escape(name) + r"\.[^.(]+(\(|$)")
    return {k: v for k, v in cases.items() if exact.search(k) or whole_class.search(k)}


def compile_errors(log_path: str) -> list[str]:
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf8", errors="replace") as f:
        return sorted({line.strip() for line in f if "error CS" in line})[:20]


# ---------------------------------------------------------------- Open Editor (live) runner

def _cli(ctx, *args: str, timeout: int = 120) -> tuple[int, str]:
    cmd = [os.path.expandvars(ctx.cfg["unity_cli"])] + list(args) + ["--project-path", ctx.root, "--no-banner"]
    return ctx.sh(cmd, timeout=timeout)


def live_wanted(ctx, assembly: str, category: str | None) -> bool:
    live = ctx.cfg.get("live_tests") or {}
    if live is True:
        return True
    if not live:
        return False
    return category in live.get("categories", []) or assembly in live.get("assemblies", [])


def live_ready(ctx) -> bool:
    if ctx.batch or not ctx.cfg.get("live_tests") or not ctx.cfg.get("unity_cli"):
        return False

    def probe() -> bool:
        try:
            _, out = _cli(ctx, "status", "--format", "json", timeout=60)
            data = json.loads(out[out.index("{") :])
            instances = (data.get("data") or {}).get("instances", [])
            return any(inst.get("state") == "ready" for inst in instances)
        except (CheckError, ValueError):
            return False

    return ctx.memo(("live_ready",), probe)


def live_again(ctx) -> None:
    if not getattr(ctx, "reopen_editor", False) or ctx.batch or not ctx.cfg.get("live_tests") or not ctx.cfg.get("unity_cli"):
        return
    wait_unity_gone(ctx)
    reopen_editor(ctx)
    try:
        _cli(ctx, "status", "--until-ready", "--timeout", "900", timeout=1000)
    except CheckError:
        pass
    for key in (("live_ready",), ("live_settled",), ("live_compile",)):
        ctx.cache.pop(key, None)


def live_compile(ctx) -> list[str]:
    def run() -> list[str]:
        _, out = _cli(ctx, "recompile", "--format", "json", "--timeout", "900", timeout=1000)
        with open(ctx.log("live_compile.json"), "w", encoding="utf8") as f:
            f.write(out)
        try:
            data = json.loads(out[out.index("{") :])
        except ValueError:
            raise CheckError("Editor đang mở không trả lời recompile: " + out[-200:])

        payload = data.get("data") or {}
        errors: list[str] = []
        for err in payload.get("errors") or []:
            raw = err.get("raw") or f"{err.get('file')}({err.get('line')},{err.get('column')}): error {err.get('code')}: {err.get('message')}"
            errors.append(raw)
        if not errors and (payload.get("compilationFailed") or payload.get("failed")):
            errors = ["Editor báo biên dịch hỏng (không kèm dòng lỗi)"]
        if not errors and data.get("success") is not True:
            msg = "; ".join(str(e.get("message", "")) for e in data.get("errors", []))[:300]
            raise CheckError("recompile trong Editor đang mở hỏng: " + msg)

        _cli(ctx, "status", "--until-ready", "--timeout", "300", timeout=360)
        return sorted(set(errors))[:20]

    return ctx.memo(("live_compile",), run)


def _runner_class(ctx) -> str:
    live = ctx.cfg.get("live_tests")
    if isinstance(live, dict) and live.get("runner"):
        return live["runner"]
    return "HarnessKit.EditorTools.HarnessTests"


def _cs_literal(text: str | None) -> str:
    return '@"' + (text or "").replace('"', '""') + '"'


def live_wait(ctx, xml: str, timeout: int) -> bool:
    if not _default_sh_is_active(ctx):
        return os.path.exists(xml)
    start = time.time()
    checked = start
    while time.time() - start < timeout:
        if os.path.exists(xml):
            return True
        time.sleep(2)
        if time.time() - checked > 60:
            checked = time.time()
            if not unity_busy(ctx):
                return os.path.exists(xml)
    return False


def live_run_tests(ctx, platform, assembly, category, group, xml, log, timeout: int = 2400):
    try:
        errors = live_compile(ctx)
    except CheckError:
        return None
    if errors:
        return {"compile_errors": errors, "cases": {}, "messages": {}, "how": "live"}

    if category == "Network":
        settle = ctx.cfg.get("live_settle_seconds", 120)
        ctx.memo(("live_settled",), lambda: _sleep(ctx, settle) or True)

    for stale in (xml, xml + ".tmp"):
        if os.path.exists(stale):
            os.remove(stale)

    runner = _runner_class(ctx)
    args = ", ".join(
        _cs_literal(val)
        for val in (platform, assembly, category, group, xml.replace("\\", "/"), log.replace("\\", "/"))
    )
    call = f"return {runner}.Run({args});"

    answer = ""
    for attempt in (1, 2):
        try:
            _, answer = _cli(ctx, "command", "script", "eval", "--caller", "plugin", "--skill", "unity-cli", "--timeout", "120", call, timeout=180)
        except CheckError:
            return None
        if "started" in answer:
            break
        if attempt == 1 and ("busy" in answer or "playing" in answer):
            _cli(ctx, "command", "script", "eval", "--caller", "plugin", "--skill", "unity-cli", f"return {runner}.Reset();", timeout=120)
            _sleep(ctx, 5)
            continue
        return None

    if "started" not in answer:
        return None

    if not live_wait(ctx, xml, timeout):
        try:
            _cli(ctx, "command", "script", "eval", "--caller", "plugin", "--skill", "unity-cli", f"return {runner}.Reset();", timeout=120)
        except CheckError:
            pass
        raise CheckError(f"quá {timeout} giây hoặc Editor tắt giữa chừng: test trong Editor đang mở ({os.path.basename(log)})")

    return {"compile_errors": [], "cases": parse_nunit(xml), "messages": parse_nunit_messages(xml), "how": "live"}


def live_second_look(ctx, run: dict, platform, assembly, category, xml, log) -> dict:
    """Re-runs up to live_retry_max failed Network tests once to separate timing noise from real bugs."""
    limit = ctx.cfg.get("live_retry_max", 3)
    failed = sorted(k for k, v in run["cases"].items() if v == "Failed")
    run["retried"] = {}
    if category != "Network" or not failed or len(failed) > limit:
        return run

    xml2 = xml[:-4] + ".again.xml"
    log2 = log[:-4] + ".again.log"
    group = "^(" + "|".join(re.escape(n) for n in failed) + ")$"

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
            msg = run["messages"].get(name, "")
            run["messages"][name] = (msg + " [chạy lại không khởi động được: Editor bận]").strip()
        return run
    if again["compile_errors"]:
        return run

    for name in failed:
        if again["cases"].get(name) == "Passed":
            run["cases"][name] = "Passed"
            run["retried"][name] = run["messages"].pop(name, "")

    if run["retried"]:
        flaky_log = os.path.join(ctx.harness, "logs", "flaky.jsonl")
        os.makedirs(os.path.dirname(flaky_log), exist_ok=True)
        with open(flaky_log, "a", encoding="utf8") as f:
            for name, msg in run["retried"].items():
                f.write(json.dumps({"at": now(), "test": name, "first": msg}, ensure_ascii=False) + "\n")
                if hasattr(ctx, "quarantine"):
                    ctx.quarantine.record_flake(name, error=msg)
    return run


# ---------------------------------------------------------------- Batch Unity runner

def run_unity(ctx, cmd: list[str], xml: str, timeout: int) -> tuple[int, str]:
    """Runs batch Unity and kills a hanging process after results file stays unchanged."""
    if not _default_sh_is_active(ctx):
        return ctx.sh(cmd, timeout=timeout)

    grace = ctx.cfg.get("hang_after_results", 90)
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    start = time.time()
    seen = None
    while proc.poll() is None:
        time.sleep(3)
        if time.time() - start > timeout:
            proc.kill()
            raise CheckError(f"quá {timeout} giây: Unity chạy test")
        if os.path.exists(xml):
            stamp = (os.path.getsize(xml), os.path.getmtime(xml))
            if seen and seen[0] == stamp and time.time() - seen[1] > grace:
                proc.kill()
                break
            if not seen or seen[0] != stamp:
                seen = (stamp, time.time())
    return proc.returncode, ""


def unity_run_tests(ctx, platform: str, assembly: str, category: str | None = None, names: list[str] | None = None) -> dict:
    key = ("unity", platform, assembly, category, tuple(names or ()))

    def run() -> dict:
        tag = _slug(f"{platform}_{assembly}_{category or 'all'}")
        if names:
            tag += "_" + hashlib.sha1("|".join(names).encode()).hexdigest()[:8]
        xml = ctx.log(tag + ".xml")
        log = ctx.log(tag + ".log")
        group = "(" + "|".join(re.escape(n) for n in names) + ")" if names else None

        use_live = live_wanted(ctx, assembly, category) or (bool(names) and bool(ctx.cfg.get("live_named")))
        if use_live:
            live_again(ctx)
        if use_live and live_ready(ctx):
            got = live_run_tests(ctx, platform, assembly, category, group, xml, log)
            if got is not None:
                return live_second_look(ctx, got, platform, assembly, category, xml, log)

        cmd = [
            ctx.tool("unity"),
            "-batchmode",
            "-projectPath",
            ctx.root,
            "-runTests",
            "-testPlatform",
            platform,
            "-assemblyNames",
            assembly,
            "-testResults",
            xml,
            "-logFile",
            log,
        ]
        if category:
            cmd += ["-testCategory", category]
        if group:
            cmd += ["-testFilter", group]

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
                if os.path.exists(log):
                    os.replace(log, log[:-4] + ".try1.log")
                wait_unity_gone(ctx)

        raise CheckError(f"Unity không ghi kết quả test, hai lượt ({os.path.basename(log)})")

    return ctx.memo(key, run)


# ---------------------------------------------------------------- Verdict & Checks

def log_other_red(ctx, task: dict, others: list[str], messages: dict[str, str]) -> None:
    path = os.path.join(ctx.harness, "logs", "other_red.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M")
    with open(path, "a", encoding="utf8") as f:
        for name in others:
            f.write(f"- {stamp} {task.get('id')}: {name}: {messages.get(name, '')}\n")


def names_verdict(
    cid: str,
    cases: dict[str, str],
    names: list[str],
    what: str,
    known: dict[str, str] | None = None,
    other_red_log=None,
    strict: bool = False,
):
    if not names:
        bad = sorted(k for k, v in cases.items() if v != "Passed")
        if not cases:
            return make_result(cid, FAIL, f"{what}: không có test nào chạy")
        if bad:
            return make_result(cid, FAIL, f"{what}: {len(bad)}/{len(cases)} test không đạt", bad[:20], meta={"failed_tests": bad})
        return make_result(cid, PASS, f"{what}: {len(cases)}/{len(cases)} đạt")

    missing: list[str] = []
    failed: list[str] = []
    passed = 0
    mine: set[str] = set()

    for name in names:
        found = find_cases(cases, name)
        mine.update(found)
        if not found:
            missing.append(name)
        elif any(v != "Passed" for v in found.values()):
            failed.append(name)
        else:
            passed += 1

    ignored_states = ("Passed", "Skipped", "Ignored", "Inconclusive")
    others = sorted(k for k, v in cases.items() if k not in mine and v not in ignored_states)

    waiting: dict[str, str] = {}
    for name, owner in (known or {}).items():
        for matched in find_cases(cases, name):
            if matched in others:
                waiting[matched] = owner
    others = [k for k in others if k not in waiting]

    notes = [f"đỏ đã biết, không tính cho task này: {k} (thuộc {t}, đang kẹt chờ người duyệt)" for k, t in sorted(waiting.items())]
    meta = {"failed_tests": list(failed), "missing_tests": list(missing), "other_red": list(others)}

    if strict and others:
        detail = (
            [f"chưa có test: {n}" for n in missing]
            + [f"không đạt: {n}" for n in failed]
            + [f"test khác cùng lần chạy không đạt: {n}" for n in others[:10]]
            + notes
        )
        return make_result(cid, FAIL, f"{what}: {passed}/{len(names)} đạt, {len(others)} test khác đỏ", detail, meta=meta)

    warn = [
        f"cảnh báo, test khác cùng lần chạy không đạt (ghi vào harness/logs/other_red.md, không tính cho task): {n}"
        for n in others[:10]
    ]
    if others and other_red_log:
        other_red_log(others)

    if missing or failed:
        detail = [f"chưa có test: {n}" for n in missing] + [f"không đạt: {n}" for n in failed] + warn + notes
        return make_result(cid, FAIL, f"{what}: {passed}/{len(names)} đạt", detail, meta=meta)

    summary = f"{what}: {passed}/{len(names)} đạt"
    if others:
        summary += f", {len(others)} test khác đỏ (cảnh báo)"
    if waiting:
        summary += f", {len(waiting)} test đỏ đã biết của task đang kẹt"
    return make_result(cid, PASS, summary, warn + notes, meta=meta)


def _same_group_unity_names(task: dict, chk: dict) -> list[str]:
    names: list[str] = []
    for crit in task.get("criteria", []):
        for other in crit.get("checks", []):
            if (
                other.get("kind") == "unity_test"
                and other.get("platform") == chk["platform"]
                and other.get("assembly") == chk["assembly"]
                and other.get("category") == chk.get("category")
            ):
                names.extend(other.get("names", []))
    return sorted(set(names))


def check_unity_test(ctx, task: dict, chk: dict):
    cid = f"C-UNITY[{chk['assembly']}]"
    if chk.get("server"):
        from adapters import spacetimedb
        spacetimedb.require_server(ctx)

    names = None
    is_gate = bool(task.get("gate")) or str(task.get("id", "")).endswith("GATE")
    if chk.get("category") == "Network" and chk["names"]:
        names = list(chk["names"]) + list(ctx.cfg.get("network_smoke", []))
    elif chk["names"] and not is_gate and ctx.cfg.get("task_tests_only"):
        names = _same_group_unity_names(task, chk)

    run = unity_run_tests(ctx, chk["platform"], chk["assembly"], chk.get("category"), names)
    if run["compile_errors"]:
        return make_result(cid, FAIL, "lỗi biên dịch Unity", run["compile_errors"])

    known = {n: t for n, t in ctx.known_red.items() if t != task["id"]}
    if hasattr(ctx, "quarantine"):
        for qname in ctx.quarantine.quarantined_names():
            known.setdefault(qname, "quarantine")
    res = names_verdict(
        cid,
        run["cases"],
        chk["names"],
        f"{chk['platform']} {chk['assembly']}",
        known=known,
        other_red_log=lambda others: log_other_red(ctx, task, others, run.get("messages", {})),
        strict=ctx.cfg.get("other_red") == "fail",
    )
    if res.exit == FAIL:
        res.detail += [f"  {n.split('.')[-1]}: {m}" for n, m in sorted(run.get("messages", {}).items()) if m][:10]
    if run.get("retried"):
        res.summary += f", {len(run['retried'])} test chạy lại mới đạt"
        res.detail += [
            f"chạy lại mới đạt: {n.split('.')[-2]}.{n.split('.')[-1]}: {m}"
            for n, m in sorted(run["retried"].items())
        ]
    return res


def check_compile(ctx, task: dict, chk=None):
    cid = "C-COMPILE"
    ran = [v for k, v in ctx.cache.items() if isinstance(k, tuple) and k[0] == "unity"]
    if ran:
        errs = [e for r in ran for e in r["compile_errors"]]
        msg = "lỗi biên dịch Unity" if errs else "Unity biên dịch sạch (qua lần chạy test)"
        return make_result(cid, FAIL if errs else PASS, msg, errs)

    def run() -> tuple[int, list[str]]:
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
        return make_result(cid, FAIL, "lỗi biên dịch Unity", errs or [f"Unity thoát {code}"])
    return make_result(cid, PASS, "Unity biên dịch sạch")


def check_regress(ctx, task: dict, chk=None):
    cid = "C-REGRESS"
    reg = ctx.cfg["regression"]
    base_file = os.path.join(ctx.harness, "baseline", "suite.json")
    if not os.path.exists(base_file):
        raise CheckError("thiếu baseline/suite.json (chạy: run baseline)")
    with open(base_file, encoding="utf8") as f:
        baseline = json.load(f)["tests"]

    run = unity_run_tests(ctx, reg["platform"], reg["assembly"], reg.get("category"))
    if run["compile_errors"]:
        return make_result(cid, FAIL, "lỗi biên dịch Unity", run["compile_errors"])

    cases = run["cases"]
    gone = [n for n in baseline if n not in cases]
    broken = [n for n in baseline if cases.get(n) not in (None, "Passed")]
    if gone or broken:
        detail = [f"mất: {n}" for n in gone] + [f"hỏng: {n}" for n in broken]
        return make_result(cid, FAIL, f"bộ test cũ: mất {len(gone)}, hỏng {len(broken)}", detail)
    return make_result(cid, PASS, f"bộ test cũ: {len(baseline)}/{len(baseline)} đạt")


def check_dotnet_test(ctx, task: dict, chk: dict):
    cid = f"C-DOTNET[{os.path.basename(norm(chk['project']))}]"
    if chk.get("server"):
        from adapters import spacetimedb
        spacetimedb.require_server(ctx)

    proj_path = ctx.abs(chk["project"])
    if not os.path.exists(proj_path):
        return make_result(cid, FAIL, f"chưa có project test {chk['project']}")

    filt = chk.get("filter")
    suffix = "_" + hashlib.sha1(filt.encode()).hexdigest()[:8] if filt else ""
    stem = _slug("dotnet_" + chk["project"] + suffix)

    def run() -> dict:
        trx = ctx.log(stem + ".trx")
        if os.path.exists(trx):
            os.remove(trx)
        cmd = ["dotnet", "test", proj_path, "--nologo", "--logger", f"trx;LogFileName={trx}"]
        if filt:
            cmd += ["--filter", filt]
        code, out = ctx.sh(cmd, timeout=chk.get("timeout", 1800))
        with open(ctx.log(stem + ".log"), "w", encoding="utf8") as f:
            f.write(out)
        if not os.path.exists(trx):
            errs = [line.strip() for line in out.splitlines() if " error " in line][:20]
            return {"build_failed": errs or [f"dotnet test thoát {code}"], "cases": {}}
        return {"build_failed": [], "cases": parse_trx(trx)}

    run_res = ctx.memo(("dotnet", norm(chk["project"]), filt), run)
    if run_res["build_failed"]:
        return make_result(cid, FAIL, "project test không build được", run_res["build_failed"])

    return names_verdict(
        cid,
        run_res["cases"],
        chk["names"],
        f"dotnet {chk['project']}",
        other_red_log=lambda others: log_other_red(ctx, task, others, {}),
        strict=ctx.cfg.get("other_red") == "fail",
    )


# ---------------------------------------------------------------- Adapter hooks

def unity_meta_companion(path: str, allowed: list[str], ok_paths: list[str]) -> bool:
    """Allows Unity X.meta next to allowed X, and Folder.meta for folders holding allowed files."""
    if not path.endswith(".meta"):
        return False
    stem = path[:-5]
    return match_any(stem, allowed) or any(o.startswith(stem + "/") for o in ok_paths)


def _generic_checks(ctx, task: dict, files: list[str]) -> list[tuple[str, object]]:
    import checks

    def touches(key: str) -> bool:
        pats = ctx.cfg.get(key) or []
        return bool(pats) and touches_patterns(files, pats)

    out: list[tuple[str, object]] = []
    if touches("unity_code") or touches("server_code"):
        out.append(("compile", lambda: checks._guard("C-COMPILE", lambda: check_compile(ctx, task))))
    if touches("gameplay_code"):
        out.append(("regress", lambda: checks._guard("C-REGRESS", lambda: check_regress(ctx, task))))
    return out


def _run_cmd(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf8", errors="replace", timeout=timeout)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)


def _adb_path(cfg: dict) -> str:
    unity_dir = os.path.dirname(os.path.expandvars(cfg["unity"]))
    return os.path.join(unity_dir, "Data", "PlaybackEngines", "AndroidPlayer", "SDK", "platform-tools", "adb.exe")


def _bootstrap_items(harness, stage: str) -> list[tuple[str, bool, str]]:
    cfg = harness.cfg
    if not cfg.get("unity"):
        return []
    if stage == "env":
        unity_exe = os.path.expandvars(cfg["unity"])
        lock_file = os.path.join(harness.root, "Temp", "UnityLockfile")
        locked = os.path.exists(lock_file) and "Unity.exe" in _run_cmd(["tasklist", "/FI", "IMAGENAME eq Unity.exe", "/NH"])[1]
        return [
            ("Unity editor", os.path.isfile(unity_exe), "sửa đường dẫn 'unity' trong harness/config.json"),
            ("không Editor nào đang mở project", not locked, "đóng Unity Editor (check chạy Unity ở chế độ batch)"),
        ]
    if stage == "device":
        adb = _adb_path(cfg)
        _, out = _run_cmd([adb, "devices"])
        connected = any(line.strip().endswith("device") for line in out.splitlines()[1:])
        items = [("thiết bị nối qua adb", connected, "cắm cáp và cho phép USB debugging")]
        if connected:
            _, power = _run_cmd([adb, "shell", "dumpsys", "power"])
            items.append(("thiết bị đang thức", "mWakefulness=Awake" in power, "đánh thức thiết bị (đang ngủ thì app không mở được)"))
        return items
    return []


def cmd_baseline(harness, args) -> int:
    reg = harness.cfg["regression"]
    logdir = os.path.join(harness.dir, "logs", "baseline", time.strftime("%Y%m%dT%H%M%S"))
    ctx = harness.ctx(logdir)
    run = unity_run_tests(ctx, reg["platform"], reg["assembly"], reg.get("category"))
    bad = [k for k, v in run["cases"].items() if v != "Passed"]
    if run["compile_errors"] or bad or not run["cases"]:
        print("không ghi baseline: bộ test chưa sạch", (run["compile_errors"] or bad)[:5])
        return 1
    write_json(
        os.path.join(harness.dir, "baseline", "suite.json"),
        {"at": now(), "commit": harness.head(), "tests": sorted(run["cases"])},
    )
    print(f"baseline: {len(run['cases'])} test")
    return 0


def _label_unity(c: dict) -> str:
    names = ": " + ", ".join(f"`{n}`" for n in c["names"]) if c["names"] else " (cả bộ)"
    srv = " (cần server)" if c.get("server") else ""
    return f"test Unity {c['platform']} `{c['assembly']}`{names}{srv}"


def _label_dotnet(c: dict) -> str:
    names = ", ".join(f"`{n}`" for n in c["names"])
    srv = " (cần server)" if c.get("server") else ""
    return f"test .NET `{c['project']}`: {names}{srv}"


ADAPTER = Adapter(
    name="unity",
    checks={
        "unity_test": check_unity_test,
        "dotnet_test": check_dotnet_test,
        "compile": check_compile,
        "regress": check_regress,
    },
    labels={
        "unity_test": _label_unity,
        "dotnet_test": _label_dotnet,
        "compile": lambda _: "Unity biên dịch sạch",
        "regress": lambda _: "bộ test gameplay cũ không mất, không hỏng test nào",
    },
    generic_checks=_generic_checks,
    scope_companions=unity_meta_companion,
    bootstrap_items=_bootstrap_items,
    commands={"baseline": cmd_baseline},
    teardown=reopen_editor,
)
