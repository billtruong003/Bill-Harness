"""Pluggable CLI agent runners (claude, codex, gemini, custom, mock) with watchdog & model routing."""
from dataclasses import dataclass
import json
import os
import re
import subprocess
import time
from typing import Any, Callable

TRANSIENT_RE = re.compile(
    r"(rate.?limit|too many requests|429|overloaded|503|502|connection reset|timed? out|temporarily unavailable)",
    re.IGNORECASE,
)

DEFAULT_CLAUDE_ALLOWED = [
    "Bash",
    "PowerShell",
    "Read",
    "Edit",
    "Write",
    "Glob",
    "Grep",
    "TodoWrite",
    "WebSearch",
    "WebFetch",
]

DEFAULT_CLAUDE_DENIED = [
    "Bash(git push:*)",
    "Bash(git push)",
    "Bash(ssh:*)",
    "Bash(scp:*)",
    "PowerShell(git push:*)",
    "Edit(harness/approvals/**)",
    "Write(harness/approvals/**)",
    "Edit(harness/thresholds.json)",
    "Write(harness/thresholds.json)",
    "Edit(harness/lib/**)",
    "Write(harness/lib/**)",
]


@dataclass
class RunOutcome:
    ok: bool
    output: str = ""
    cost_usd: float = 0.0
    turns: int = 0
    transient_error: bool = False
    timed_out: bool = False
    error: str = ""


def select_model(cfg: dict, *, role: str = "worker", size: str = "M", attempt: int = 1, override: str = "") -> str:
    """Routes model by role (worker vs reviewer), task size (S/M/L), and retry attempt."""
    if override:
        return override
    auto_cfg = cfg.get("autopilot") or {}
    models = auto_cfg.get("models") or {}
    if role == "reviewer":
        return models.get("reviewer") or models.get("L") or auto_cfg.get("model") or "claude-opus-5-5"
    if attempt > 1 and models.get("retry"):
        return models["retry"]
    return models.get(size) or auto_cfg.get("model") or "claude-opus-5-5"


def _kill_process_tree(proc: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=15)
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _run_with_watchdog(
    cmd: list[str],
    *,
    cwd: str,
    timeout: int,
    env: dict[str, str] | None = None,
    stream_log: str | None = None,
) -> tuple[int, str, bool]:
    """Executes cmd with a hard wall-clock timeout and full process-tree cleanup."""
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf8",
        errors="replace",
        env=env,
    )
    try:
        out, _ = proc.communicate(timeout=timeout)
        timed_out = False
        code = proc.returncode
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc)
        try:
            out, _ = proc.communicate(timeout=5)
        except Exception:
            out = ""
        timed_out = True
        code = 124

    if stream_log:
        os.makedirs(os.path.dirname(stream_log), exist_ok=True)
        with open(stream_log, "w", encoding="utf8") as f:
            f.write(out or "")
    return code, out or "", timed_out


def _clean_claude_env(allow_login: bool = False) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC_"))}
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if key:
        env["ANTHROPIC_API_KEY"] = key
    elif not allow_login:
        # Leave absent; caller may still allow login or fail explicitly.
        pass
    return env


def _parse_claude_stream(raw: str) -> tuple[str, float, int, str]:
    text = ""
    cost = 0.0
    turns = 0
    subtype = ""
    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if obj.get("type") == "result":
            text = str(obj.get("result") or "")
            cost = float(obj.get("total_cost_usd") or 0.0)
            turns = int(obj.get("num_turns") or 0)
            subtype = str(obj.get("subtype") or "")
    return text, cost, turns, subtype


def run_claude(
    *,
    root: str,
    prompt_file: str,
    model: str,
    budget: float,
    timeout: int,
    stream_log: str,
    cfg: dict,
    role: str = "worker",
) -> RunOutcome:
    auto_cfg = cfg.get("autopilot") or {}
    allow_login = bool(auto_cfg.get("allow_login", False))
    env = _clean_claude_env(allow_login=allow_login)
    if not env.get("ANTHROPIC_API_KEY") and not allow_login:
        return RunOutcome(ok=False, error="chưa có ANTHROPIC_API_KEY (bật autopilot.allow_login để dùng gói đăng nhập)")

    rel_prompt = os.path.relpath(prompt_file, root).replace("\\", "/")
    ask = (
        f"Đọc toàn bộ file {rel_prompt} và thực hiện đúng yêu cầu trong đó."
        if role == "worker"
        else f"Đọc toàn bộ file {rel_prompt} và trả về đúng JSON review theo yêu cầu."
    )
    allowed = ["Read", "Glob", "Grep"] if role == "reviewer" else list(DEFAULT_CLAUDE_ALLOWED)
    denied = list(DEFAULT_CLAUDE_DENIED)
    cmd = [
        auto_cfg.get("claude_bin", "claude"),
        "-p",
        ask,
        "--model",
        model,
        "--output-format",
        "stream-json",
        "--verbose",
        "--max-budget-usd",
        str(round(budget, 2)),
        "--permission-mode",
        "acceptEdits",
        "--allowedTools",
        *allowed,
        "--disallowedTools",
        *denied,
        "--no-session-persistence",
    ]
    code, raw, timed_out = _run_with_watchdog(cmd, cwd=root, timeout=timeout, env=env, stream_log=stream_log)
    text, cost, turns, subtype = _parse_claude_stream(raw)
    if timed_out:
        return RunOutcome(ok=False, output=text or raw[-500:], cost_usd=cost, turns=turns, timed_out=True, error=f"timeout sau {timeout}s")
    transient = code != 0 and bool(TRANSIENT_RE.search(raw[-2000:]))
    return RunOutcome(
        ok=code == 0 and subtype != "error_during_execution",
        output=text or raw[-1000:],
        cost_usd=cost,
        turns=turns,
        transient_error=transient,
        error="" if code == 0 else f"claude thoát {code} ({subtype or 'error'})",
    )


def run_codex(
    *,
    root: str,
    prompt_file: str,
    model: str,
    budget: float,
    timeout: int,
    stream_log: str,
    cfg: dict,
    role: str = "worker",
) -> RunOutcome:
    auto_cfg = cfg.get("autopilot") or {}
    rel_prompt = os.path.relpath(prompt_file, root).replace("\\", "/")
    ask = f"Read {rel_prompt} completely and execute the exact instructions inside."
    cmd = [auto_cfg.get("codex_bin", "codex"), "exec", "--full-auto"]
    if model:
        cmd += ["--model", model]
    cmd.append(ask)
    code, raw, timed_out = _run_with_watchdog(cmd, cwd=root, timeout=timeout, stream_log=stream_log)
    transient = code != 0 and bool(TRANSIENT_RE.search(raw[-2000:]))
    return RunOutcome(
        ok=code == 0 and not timed_out,
        output=raw[-2000:],
        timed_out=timed_out,
        transient_error=transient,
        error="" if code == 0 else f"codex thoát {code}",
    )


def run_gemini(
    *,
    root: str,
    prompt_file: str,
    model: str,
    budget: float,
    timeout: int,
    stream_log: str,
    cfg: dict,
    role: str = "worker",
) -> RunOutcome:
    auto_cfg = cfg.get("autopilot") or {}
    rel_prompt = os.path.relpath(prompt_file, root).replace("\\", "/")
    ask = f"Read {rel_prompt} completely and follow every instruction inside."
    cmd = [auto_cfg.get("gemini_bin", "gemini"), "-p", ask, "--yolo"]
    if model:
        cmd += ["--model", model]
    code, raw, timed_out = _run_with_watchdog(cmd, cwd=root, timeout=timeout, stream_log=stream_log)
    transient = code != 0 and bool(TRANSIENT_RE.search(raw[-2000:]))
    return RunOutcome(
        ok=code == 0 and not timed_out,
        output=raw[-2000:],
        timed_out=timed_out,
        transient_error=transient,
        error="" if code == 0 else f"gemini thoát {code}",
    )


def run_custom(
    *,
    root: str,
    prompt_file: str,
    model: str,
    budget: float,
    timeout: int,
    stream_log: str,
    cfg: dict,
    role: str = "worker",
) -> RunOutcome:
    custom = ((cfg.get("autopilot") or {}).get("custom_cmd")) or []
    if not custom:
        return RunOutcome(ok=False, error="chưa cấu hình autopilot.custom_cmd trong config.json")
    vars_map = {"prompt_file": prompt_file, "model": model, "budget": str(budget), "role": role}
    cmd = [part.format(**vars_map) for part in custom]
    code, raw, timed_out = _run_with_watchdog(cmd, cwd=root, timeout=timeout, stream_log=stream_log)
    transient = code != 0 and bool(TRANSIENT_RE.search(raw[-2000:]))
    return RunOutcome(
        ok=code == 0 and not timed_out,
        output=raw[-2000:],
        timed_out=timed_out,
        transient_error=transient,
        error="" if code == 0 else f"custom runner thoát {code}",
    )


RUNNERS: dict[str, Callable[..., RunOutcome]] = {
    "claude": run_claude,
    "codex": run_codex,
    "gemini": run_gemini,
    "custom": run_custom,
}


def invoke_with_backoff(
    runner_fn: Callable[..., RunOutcome],
    *,
    max_retries: int = 3,
    backoff_seconds: tuple[int, ...] = (5, 15, 45),
    sleep_fn: Callable[[float], None] = time.sleep,
    **kwargs: Any,
) -> RunOutcome:
    """Retries transient API / network / 429 errors without consuming a task attempt."""
    outcome = runner_fn(**kwargs)
    tries = 0
    while outcome.transient_error and tries < max_retries:
        delay = backoff_seconds[min(tries, len(backoff_seconds) - 1)]
        sleep_fn(delay)
        tries += 1
        outcome = runner_fn(**kwargs)
    return outcome
