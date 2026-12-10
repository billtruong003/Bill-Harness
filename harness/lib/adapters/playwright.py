"""Playwright Web E2E adapter: proves zero core changes are needed to add new stacks.

Config example:
  "adapters": ["playwright"],
  "playwright": {"cmd": ["npx", "playwright", "test"], "cwd": ".", "base_url": "http://127.0.0.1:3000"}
"""
import os
import re
import shutil
import subprocess
import urllib.request

from adapters import Adapter
import checks
from globs import touches_patterns
from models import FAIL, PASS, make_result


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text)[:60]


def _playwright_cmd(ctx, chk: dict) -> list[str]:
    pw_cfg = ctx.cfg.get("playwright") or {}
    base = list(pw_cfg.get("cmd") or ["npx", "playwright", "test"])
    if chk.get("spec"):
        base.append(chk["spec"])
    if chk.get("project"):
        base += ["--project", chk["project"]]
    if chk.get("grep"):
        base += ["-g", chk["grep"]]
    return base


def check_playwright(ctx, task: dict, chk: dict):
    spec = chk.get("spec") or "all"
    cid = f"C-PW[{spec[:36]}]"
    pw_cfg = ctx.cfg.get("playwright") or {}
    cwd = ctx.abs(chk.get("cwd") or pw_cfg.get("cwd") or ".")
    cmd = _playwright_cmd(ctx, chk)
    timeout = chk.get("timeout", 600)

    def _run():
        code, out = ctx.sh(cmd, cwd=cwd, timeout=timeout)
        with open(ctx.log("pw_" + _slug(spec) + ".log"), "w", encoding="utf8") as f:
            f.write(out)
        return code, out

    code, out = ctx.memo(("playwright", tuple(cmd), cwd), _run)
    tail = checks.trim_failure_log(out, max_lines=25)
    if code != 0:
        return make_result(cid, FAIL, f"Playwright thoát {code}", tail)
    return make_result(cid, PASS, f"Playwright đạt ({spec})")


def _generic_checks(ctx, task: dict, files: list[str]) -> list[tuple[str, object]]:
    pw_cfg = ctx.cfg.get("playwright") or {}
    when = pw_cfg.get("smoke_when") or []
    smoke_spec = pw_cfg.get("smoke_spec")
    if not when or not smoke_spec or not touches_patterns(files, when):
        return []
    chk = {"kind": "playwright", "spec": smoke_spec}
    return [("playwright_smoke", lambda c=chk: checks.run_one(ctx, task, c))]


def _bootstrap_items(harness, stage: str) -> list[tuple[str, bool, str]]:
    pw_cfg = harness.cfg.get("playwright") or {}
    if stage == "env":
        has_npx = shutil.which("npx") is not None
        return [("npx / Node cho Playwright", has_npx, "cài Node.js và chạy `npx playwright install`")]
    if stage == "server" and pw_cfg.get("base_url"):
        url = pw_cfg["base_url"]
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                up = resp.status < 500
        except Exception:
            up = False
        return [(f"web app trả lời tại {url}", up, "khởi động dev server web trước khi chạy E2E")]
    return []


ADAPTER = Adapter(
    name="playwright",
    checks={"playwright": check_playwright},
    labels={"playwright": lambda c: f"Playwright E2E `{c.get('spec') or 'cả bộ'}`"},
    generic_checks=_generic_checks,
    bootstrap_items=_bootstrap_items,
)
