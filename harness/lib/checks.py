"""Core check runner with fail-fast ordering, tiered ratchet, cmd memoization, log trimming, and quarantine.

Exit codes: 0 PASS, 1 FAIL (task issue), 2 ERROR (harness/env issue), 3 PENDING (human).
Stack-specific checks (Unity, SpacetimeDB, Playwright...) live under lib/adapters/.
"""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from typing import Any, Callable

import adapters as A
import approvals
import config
import git_ops
from globs import match_any, norm, touches_patterns
from models import CheckError, CheckResult, ERROR, FAIL, PASS, PENDING, RESULT_SECTIONS, make_result
from quarantine import QuarantineStore
import tasks as T

COORDINATOR_PREFIX = "harness:"
TASK_SUBJECT = re.compile(r"^(T-[A-Z0-9]+-[A-Z0-9]+):")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
TIER_ORDER = {"fast": 0, "group": 1, "full": 2}
TEST_FILE_RE = re.compile(r"(^|/)(tests?/|__tests__/|.*(_test|\.test|\.spec|Tests)\.[A-Za-z0-9]+$|test_[^/]+\.py$)", re.IGNORECASE)
ERROR_LINE_RE = re.compile(
    r"(assert|error|fail|exception|traceback|expected|actual|^\s*E\s+|^\s*FAILED\b|^\s*FAIL\b|:\d+:)",
    re.IGNORECASE,
)


def result(cid: str, code: int, summary: str, detail: list[str] | None = None, meta: dict | None = None) -> CheckResult:
    return make_result(cid, code, summary, detail, meta)


def trim_failure_log(text: str, max_lines: int = 30, max_width: int = 200) -> list[str]:
    """Compresses verbose tool/test output down to <= max_lines high-signal error lines."""
    clean_lines = [ANSI_RE.sub("", line).rstrip() for line in (text or "").splitlines()]
    non_empty = [line[:max_width] for line in clean_lines if line.strip()]
    if len(non_empty) <= max_lines:
        return non_empty

    important = [line for line in non_empty if ERROR_LINE_RE.search(line)]
    tail = non_empty[-(max_lines // 2) :]

    picked: list[str] = []
    seen: set[str] = set()
    for line in important[: max_lines - len(tail)] + tail:
        if line not in seen:
            seen.add(line)
            picked.append(line)
    if len(picked) > max_lines:
        picked = picked[-max_lines:]
    return picked


class Ctx:
    """Shared context for one post/audit invocation; memoizes expensive tool runs."""

    def __init__(self, root: str, harness: str, cfg: dict, logdir: str, sh: Callable | None = None):
        self.root = root
        self.harness = harness
        self.cfg = cfg
        self.logdir = logdir
        self.cache: dict[Any, Any] = {}
        self.sh = sh or _sh
        self.adapters = A.load_for_config(cfg)
        self.audit_phase: Callable | None = None
        self.batch = False
        self.fail_fast = True
        self.max_tier = "fast"
        self.finished_scopes: dict[str, list[str]] = {}
        self.known_red: dict[str, str] = {}
        self.started_at: float | None = None
        self.quarantine = QuarantineStore(harness, threshold=int(cfg.get("flaky_threshold", 2)))
        os.makedirs(logdir, exist_ok=True)

    def abs(self, rel: str) -> str:
        return os.path.join(self.root, norm(rel))

    def tool(self, key: str) -> str:
        return os.path.expandvars(self.cfg[key])

    def log(self, name: str) -> str:
        return os.path.join(self.logdir, name)

    def memo(self, key: Any, fn: Callable) -> Any:
        if key not in self.cache:
            self.cache[key] = fn()
        return self.cache[key]


def _sh(cmd: list[str], cwd: str | None = None, timeout: int = 3600, env: dict | None = None) -> tuple[int, str]:
    merged = dict(os.environ)
    merged["MSBUILDDISABLENODEREUSE"] = "1"
    if env:
        merged.update(env)
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf8",
            errors="replace",
            timeout=timeout,
            env=merged,
        )
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except FileNotFoundError as exc:
        raise CheckError(f"không chạy được {cmd[0]}: {exc}")
    except subprocess.TimeoutExpired:
        raise CheckError(f"quá {timeout} giây: {' '.join(map(str, cmd[:4]))}")


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text)[:60]


def _read_norm(path: str) -> str:
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        return f.read().replace("\r\n", "\n")


# ---------------------------------------------------------------- Core checks

def check_cmd(ctx: Ctx, task: dict, chk: dict) -> CheckResult:
    """Runs an arbitrary command with memoization, optional 1x flaky retry, and compressed error logs."""
    raw_run = chk["run"]
    name = chk.get("name") or (raw_run if isinstance(raw_run, str) else " ".join(raw_run))
    cid = f"C-CMD[{name[:40]}]"
    run = (["cmd", "/c", raw_run] if os.name == "nt" else ["sh", "-c", raw_run]) if isinstance(raw_run, str) else list(raw_run)
    cwd = ctx.abs(chk.get("cwd") or ".")
    expect = chk.get("expect")
    timeout = chk.get("timeout", 1800)
    allow_retry = bool(chk.get("flaky_retry") or ctx.cfg.get("flaky_retry"))

    def _passed(code: int, out: str) -> bool:
        return code == 0 and (not expect or expect in out)

    def _exec() -> dict:
        code, out = ctx.sh(run, cwd=cwd, timeout=timeout)
        retried = False
        first_err = ""
        if not _passed(code, out) and allow_retry:
            first_err = "; ".join(trim_failure_log(out, max_lines=3)) or f"exit {code}"
            code2, out2 = ctx.sh(run, cwd=cwd, timeout=timeout)
            if _passed(code2, out2):
                code, out, retried = code2, out2, True
        with open(ctx.log("cmd_" + _slug(name) + ".log"), "w", encoding="utf8") as f:
            f.write(out)
        return {"code": code, "out": out, "retried": retried, "first_err": first_err}

    memo_key = ("cmd", tuple(run), cwd, expect)
    ran = ctx.memo(memo_key, _exec)
    code, out = ran["code"], ran["out"]

    if ran["retried"]:
        quarantined = ctx.quarantine.record_flake(cid, task_id=task.get("id", ""), error=ran["first_err"])
        note = " (đã đưa vào quarantine)" if quarantined else ""
        return make_result(
            cid,
            PASS,
            f"thoát 0 (chạy lại mới đạt{note})",
            [f"lần 1 đỏ: {ran['first_err']}"],
            meta={"flaky": True, "quarantined": quarantined},
        )

    tail = trim_failure_log(out, max_lines=int(ctx.cfg.get("failure_log_lines", 30)))
    if code != 0:
        if ctx.quarantine.is_quarantined(cid) and not ctx.cfg.get("strict_quarantine"):
            return make_result(
                cid,
                PASS,
                f"thoát {code} (quarantined — bỏ qua để không chặn task)",
                tail[:6],
                meta={"quarantined": True},
            )
        return make_result(cid, FAIL, f"thoát {code}", tail)
    if expect and expect not in out:
        return make_result(cid, FAIL, f"thoát 0 nhưng thiếu chữ '{expect}' trong output", tail)
    suffix = f", có '{expect}'" if expect else ""
    return make_result(cid, PASS, "thoát 0" + suffix)


def check_doc(ctx: Ctx, task: dict, chk: dict) -> CheckResult:
    cid = f"C-DOC[{os.path.basename(norm(chk['path']))}]"
    full = ctx.abs(chk["path"])
    if not os.path.isfile(full):
        return make_result(cid, FAIL, f"chưa có {chk['path']}")
    text = _read_norm(full).lower()
    lacking = [item for item in chk["contains"] if item.lower() not in text]
    if lacking:
        return make_result(cid, FAIL, f"{chk['path']} thiếu {len(lacking)} mục", lacking)
    return make_result(cid, PASS, f"{chk['path']} đủ mục")


def clip_seconds(ctx: Ctx, path: str) -> float | None:
    probe = shutil.which("ffprobe")
    if not probe:
        return None
    _, out = ctx.sh([probe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path])
    try:
        return float(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return 0.0


def check_clip(ctx: Ctx, task: dict, chk: dict) -> CheckResult:
    cid = f"C-CLIP[{task['id']}]"
    files = sorted(glob.glob(ctx.abs(chk["path"])), key=os.path.getmtime)
    if not files:
        return make_result(cid, FAIL, f"chưa có clip {chk['path']}", [chk.get("note", "")])
    newest = files[-1]
    if ctx.started_at and os.path.getmtime(newest) < ctx.started_at:
        return make_result(cid, FAIL, f"clip {os.path.basename(newest)} cũ hơn lúc bắt đầu task, quay lại")
    secs = clip_seconds(ctx, newest)
    if secs is None:
        raise CheckError("không có ffprobe để đo độ dài clip")
    if secs < chk["min_seconds"]:
        return make_result(cid, FAIL, f"clip {os.path.basename(newest)} dài {secs:.0f} s, cần ≥ {chk['min_seconds']} s")
    note = [chk["note"]] if chk.get("note") else []
    return make_result(cid, PASS, f"clip {os.path.relpath(newest, ctx.root)} dài {secs:.0f} s", note)


def check_manual(ctx: Ctx, task: dict, chk: dict) -> CheckResult:
    cid = f"C-MANUAL[{chk['key']}]"
    reviewer = config.get(ctx.cfg, "reviewer")
    items, reason = approvals.load(
        ctx.root,
        ctx.harness,
        task["id"],
        reviewer=reviewer,
        trailer=config.ai_trailers(ctx.cfg),
        reviewer_email=config.get(ctx.cfg, "reviewer_email"),
    )
    meta = {"manual_key": chk["key"], "note": chk["note"]}
    if chk["key"] in items:
        return make_result(cid, PASS, f"{reviewer} đã duyệt: {items[chk['key']]}", meta=meta)
    if chk.get("device"):
        who = f"cần đo trên {config.get(ctx.cfg, 'device_name')} rồi {reviewer} duyệt"
    else:
        who = f"chờ {reviewer} duyệt"
    return make_result(cid, PENDING, f"{who} ({reason or 'mục này chưa được duyệt'})", [chk["note"]], meta=meta)


def check_audit_phase(ctx: Ctx, task: dict, chk: dict) -> CheckResult:
    cid = f"C-AUDIT[{chk['phase']}]"
    if ctx.audit_phase is None:
        raise CheckError("audit_phase chỉ chạy qua máy trạng thái")
    code, summary, detail = ctx.audit_phase(chk["phase"])
    return make_result(cid, code, summary, detail)


def check_env(ctx: Ctx, task: dict, chk: dict) -> CheckResult:
    import bootstrap

    class _Shim:
        cfg = ctx.cfg
        root = ctx.root
        adapters = ctx.adapters

    stage = chk["stage"]
    items = bootstrap.items_for_stage(_Shim, stage)
    bad = [f"{name} -> {fix}" for name, ok, fix in items if not ok]
    return make_result(
        f"C-ENV[{stage}]",
        FAIL if bad else PASS,
        f"môi trường {stage}: {len(items) - len(bad)}/{len(items)} đạt",
        bad,
    )


# ---------------------------------------------------------------- Scope, Result & Test Budget

def _is_companion(path: str, allowed: list[str], ok_paths: list[str], adapters: list[A.Adapter]) -> bool:
    return any(
        adapter.scope_companions(path, allowed, ok_paths)
        for adapter in adapters
        if adapter.scope_companions
    )


def changed_files(ctx: Ctx, base: str, own: str | None = None) -> list[str]:
    """Files touched since base (commits + working tree).

    A 'harness:' coordinator commit only exempts files inside 'harness/' (never source files).
    A commit tagged with another finished task's ID exempts files inside that task's scope.
    """
    def git(*args: str) -> str:
        code, out = git_ops.run_git(ctx.root, *args, sh=ctx.sh)
        if code != 0:
            raise CheckError("git hỏng: " + out[-200:])
        return out

    paths: set[str] = set()
    log = git("log", "--name-only", "--format=@@%s", f"{base}..HEAD")
    is_coord = False
    other_scope: list[str] | None = None
    commit_files: list[str] = []

    def flush_commit() -> None:
        if is_coord:
            for p in commit_files:
                if not p.startswith("harness/"):
                    paths.add(p)
            return
        if other_scope is None:
            paths.update(commit_files)
            return
        own_files = [p for p in commit_files if match_any(p, other_scope)]
        for p in commit_files:
            if p in own_files or _is_companion(p, other_scope, own_files, ctx.adapters):
                continue
            paths.add(p)

    for line in log.splitlines():
        if line.startswith("@@"):
            flush_commit()
            commit_files = []
            subject = line[2:]
            is_coord = subject.lower().startswith(COORDINATOR_PREFIX)
            m = TASK_SUBJECT.match(subject)
            other_scope = ctx.finished_scopes.get(m.group(1)) if m and m.group(1) != own else None
        elif line.strip():
            commit_files.append(norm(line))
    flush_commit()

    working = git("diff", "--name-only", "HEAD") + "\n" + git("ls-files", "--others", "--exclude-standard")
    for line in working.splitlines():
        if line.strip() and not line.startswith(("warning:", "hint:")):
            paths.add(norm(line))
    return sorted(paths)


def scope_violations(
    paths: list[str],
    task: dict,
    approved: set[str] | tuple[str, ...] = (),
    extra_allowed: list[str] | tuple[str, ...] = (),
    adapters: list[A.Adapter] = (),
) -> list[str]:
    allowed = T.allowed_paths(task, extra_allowed=extra_allowed)
    ok = [p for p in paths if (match_any(p, allowed) and not match_any(p, T.FORBIDDEN)) or p in approved]
    bad: list[str] = []
    for path in paths:
        if path in ok:
            continue
        if match_any(path, T.FORBIDDEN):
            bad.append(path + "  (cấm: chỉ harness hoặc người duyệt sửa)")
            continue
        if _is_companion(path, allowed, ok, list(adapters)):
            continue
        bad.append(path)
    return bad


def check_scope(ctx: Ctx, task: dict, base: str) -> CheckResult:
    cid = "C-SCOPE"
    paths = changed_files(ctx, base, task["id"])
    ignore = list(ctx.cfg.get("scope_ignore") or [])
    ignored = [p for p in paths if ignore and match_any(p, ignore)]
    paths = [p for p in paths if p not in ignored]

    trailers = config.ai_trailers(ctx.cfg)
    reviewer_email = config.get(ctx.cfg, "reviewer_email")
    approved = {
        p
        for p in paths
        if match_any(p, ["harness/approvals/**"])
        and approvals._provenance(ctx.root, p, trailer=trailers, reviewer_email=reviewer_email)[0]
    }
    extra_allowed = config.get(ctx.cfg, "always_allowed")
    bad = scope_violations(paths, task, approved=approved, extra_allowed=extra_allowed, adapters=ctx.adapters)
    if bad:
        return make_result(cid, FAIL, f"{len(bad)} file ngoài phạm vi của task", bad[:30])
    note = f" ({len(ignored)} file tự ghi lại, bỏ qua)" if ignored else ""
    return make_result(cid, PASS, f"{len(paths)} file đổi, đều trong phạm vi" + note, ignored[:10])


def check_result(ctx: Ctx, task: dict) -> CheckResult:
    cid = "C-RESULT"
    rel = f"harness/results/{task['id']}.md"
    full = ctx.abs(rel)
    if not os.path.isfile(full):
        return make_result(cid, FAIL, f"chưa có {rel}")
    heads = [line.lower() for line in _read_norm(full).splitlines() if line.startswith("#")]
    lacking = [sec for sec in RESULT_SECTIONS if not any(sec in h for h in heads)]
    if lacking:
        return make_result(cid, FAIL, f"{rel} thiếu mục", [f"mục có chữ '{sec}'" for sec in lacking])
    return make_result(cid, PASS, f"{rel} đủ mục")


def check_test_budget(ctx: Ctx, task: dict, base: str) -> CheckResult | None:
    """Measures newly added lines in test files against size budget to catch test bloat."""
    budgets = config.get(ctx.cfg, "test_budget") or {}
    limit = budgets.get(task.get("size", "M"))
    if not limit or not base:
        return None

    paths = [p for p in changed_files(ctx, base, task["id"]) if TEST_FILE_RE.search(p)]
    if not paths:
        return None

    added = 0
    for rel in paths:
        full = ctx.abs(rel)
        if not os.path.isfile(full):
            continue
        code, diff = git_ops.run_git(ctx.root, "diff", "--unified=0", base, "--", rel, sh=ctx.sh)
        if code == 0 and diff.strip():
            added += sum(1 for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++"))
        else:
            # Untracked new test file
            try:
                with open(full, encoding="utf8", errors="replace") as f:
                    added += sum(1 for line in f if line.strip())
            except OSError:
                continue

    if added <= limit:
        return None
    strict = ctx.cfg.get("test_budget_mode") == "fail"
    summary = f"test mới dài {added} dòng, vượt ngưỡng {limit} cho cỡ {task['size']}"
    return make_result(
        "C-TEST-BUDGET",
        FAIL if strict else PASS,
        summary + ("" if strict else " (cảnh báo — gộp bớt test trùng lặp)"),
        [f"{p}" for p in paths[:10]],
        meta={"test_budget_exceeded": True, "added_test_lines": added, "limit": limit},
    )


# ---------------------------------------------------------------- Dispatch & Orchestration

CORE_KINDS: dict[str, Callable] = {
    "cmd": check_cmd,
    "doc": check_doc,
    "clip": check_clip,
    "manual": check_manual,
    "audit_phase": check_audit_phase,
    "env": check_env,
}

CORE_LABELS: dict[str, Callable] = {
    "cmd": lambda c: (
        f"lệnh `{c['run'] if isinstance(c['run'], str) else ' '.join(c['run'])}` thoát 0"
        + (f", output có `{c['expect']}`" if c.get("expect") else "")
    ),
    "doc": lambda c: f"tài liệu `{c['path']}`" + (" có: " + ", ".join(c["contains"]) if c["contains"] else ""),
    "manual": lambda c: (
        ("đo trên thiết bị, người duyệt xác nhận" if c.get("device") else "người duyệt xác nhận")
        + f" (`{c['key']}`): {c['note']}"
    ),
    "audit_phase": lambda c: f"audit mọi task của phase {c['phase']}",
    "env": lambda c: f"môi trường `{c['stage']}` đạt (bootstrap)",
    "clip": lambda c: f"clip `{c['path']}` ≥ {c['min_seconds']} s" + (f": {c['note']}" if c.get("note") else ""),
}


def _resolve_kind(ctx: Ctx, kind: str) -> Callable | None:
    if kind in CORE_KINDS:
        return CORE_KINDS[kind]
    for adapter in ctx.adapters:
        if kind in adapter.checks:
            return adapter.checks[kind]
    return None


def _guard(cid: str, fn: Callable) -> CheckResult:
    try:
        return fn()
    except CheckError as exc:
        return make_result(cid, ERROR, str(exc))


def _tier_allowed(chk: dict, max_tier: str) -> bool:
    chk_tier = chk.get("tier", "fast")
    return TIER_ORDER.get(chk_tier, 0) <= TIER_ORDER.get(max_tier, 0)


def run_one(ctx: Ctx, task: dict, chk: dict) -> CheckResult:
    kind = chk["kind"]
    fn = _resolve_kind(ctx, kind)
    if fn is None:
        return make_result(f"C-?[{kind}]", ERROR, f"không có loại check '{kind}'")
    return _guard(f"C-{kind.upper()}", lambda: fn(ctx, task, chk))


def generic_for(ctx: Ctx, task: dict) -> list[tuple[str, Callable]]:
    """Collects config-driven generic_checks (respecting tier) and adapter generic checks."""
    files = T.touched(task)
    out: list[tuple[str, Callable]] = []
    for entry in ctx.cfg.get("generic_checks") or []:
        if not touches_patterns(files, entry.get("when") or []):
            continue
        chk = entry.get("check") or {"kind": entry.get("name")}
        if not _tier_allowed(entry if "tier" in entry else chk, ctx.max_tier):
            continue
        name = entry.get("name") or chk.get("kind", "check")
        out.append((name, lambda c=chk: run_one(ctx, task, c)))

    smoke = ctx.cfg.get("smoke_check")
    if smoke and not task.get("gate"):
        out.append(("smoke", lambda s=smoke: run_one(ctx, task, s)))

    for adapter in ctx.adapters:
        if adapter.generic_checks:
            out.extend(adapter.generic_checks(ctx, task, files))
    return out


def _build_verdict(task: dict, rows: list[dict], fast_failed: bool = False) -> dict:
    exits = [r["exit"] for r in rows]
    if FAIL in exits or ERROR in exits:
        overall = "red"
    elif PENDING in exits:
        overall = "pending-human"
    else:
        overall = "green"
    verdict = {
        "task": task["id"],
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "overall": overall,
        "errors": [r["id"] for r in rows if r["exit"] == ERROR],
        "rows": rows,
    }
    if fast_failed:
        verdict["fast_failed"] = True
    return verdict


def run_task(ctx: Ctx, task: dict, base: str | None = None, with_scope: bool = True) -> dict:
    """Runs task checks in fail-fast order (C-SCOPE & C-RESULT before heavy tests)."""
    rows: list[dict] = []
    if base and ctx.started_at is None:
        ctx.started_at = git_ops.commit_timestamp(ctx.root, base, sh=ctx.sh)

    # Gate tasks run full tier automatically.
    effective_tier = "full" if task.get("gate") else ctx.max_tier
    prev_tier = ctx.max_tier
    ctx.max_tier = effective_tier

    try:
        # 1. Fail-fast cheap checks: scope & result file (0.1s) before heavy build/tests.
        if with_scope:
            scope_res = _guard("C-SCOPE", lambda: check_scope(ctx, task, base))
            scope_res.criterion = 0
            rows.append(scope_res.to_dict())

            result_res = _guard("C-RESULT", lambda: check_result(ctx, task))
            result_res.criterion = 0
            rows.append(result_res.to_dict())

            if ctx.fail_fast and not task.get("gate") and any(r["exit"] in (FAIL, ERROR) for r in rows):
                return _build_verdict(task, rows, fast_failed=True)

        # 2. Task criteria checks (respecting tier).
        for i, crit in enumerate(task["criteria"], 1):
            if not crit["checks"]:
                res = make_result("MISSING", ERROR, "tiêu chí chưa có check")
                res.criterion = i
                rows.append(res.to_dict())
            for chk in crit["checks"]:
                if not _tier_allowed(chk, effective_tier):
                    continue
                res = run_one(ctx, task, chk)
                res.criterion = i
                rows.append(res.to_dict())

        # 3. Generic & adapter checks.
        for _, fn in generic_for(ctx, task):
            res = fn()
            res.criterion = 0
            rows.append(res.to_dict())

        # 4. Optional test bloat check (warning by default).
        if with_scope and base:
            budget_res = check_test_budget(ctx, task, base)
            if budget_res is not None:
                budget_res.criterion = 0
                rows.append(budget_res.to_dict())
    finally:
        ctx.max_tier = prev_tier
        for adapter in ctx.adapters:
            if adapter.teardown:
                adapter.teardown(ctx)

    return _build_verdict(task, rows)


def signature(chk: dict) -> str:
    return hashlib.sha1(json.dumps(chk, sort_keys=True).encode()).hexdigest()[:10]
