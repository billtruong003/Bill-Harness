"""Environment bootstrap checks by stage (env, server, device).

Core checks git repo + config 'bootstrap.<stage>' items; stack items come from adapters.
"""
import os
import re
import subprocess

import adapters as A


def _run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf8", errors="replace", timeout=timeout)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)


def _adapters_of(harness) -> list[A.Adapter]:
    existing = getattr(harness, "adapters", None)
    return existing if existing is not None else A.load_for_config(harness.cfg)


def custom_items(harness, stage: str) -> list[tuple[str, bool, str]]:
    items: list[tuple[str, bool, str]] = []
    for entry in (harness.cfg.get("bootstrap") or {}).get(stage, []):
        run = entry["run"]
        if isinstance(run, str):
            run = ["cmd", "/c", run] if os.name == "nt" else ["sh", "-c", run]
        code, out = _run(run, entry.get("timeout", 60))
        expect = entry.get("expect")
        ok = code == 0 and (not expect or re.search(expect, out, re.M) is not None)
        items.append((entry["name"], ok, entry.get("fix", "")))
    return items


def items_for_stage(harness, stage: str) -> list[tuple[str, bool, str]]:
    items: list[tuple[str, bool, str]] = []
    if stage == "env":
        code, _ = _run(["git", "-C", harness.root, "rev-parse", "--is-inside-work-tree"])
        items.append(("git repo", code == 0, "git init trong thư mục project"))
    for adapter in _adapters_of(harness):
        if adapter.bootstrap_items:
            items.extend(adapter.bootstrap_items(harness, stage))
    items.extend(custom_items(harness, stage))
    return items


def env_items(harness) -> list[tuple[str, bool, str]]:
    return items_for_stage(harness, "env")


def server_items(harness) -> list[tuple[str, bool, str]]:
    return items_for_stage(harness, "server")


def device_items(harness) -> list[tuple[str, bool, str]]:
    return items_for_stage(harness, "device")


def run(harness, stage: str) -> int:
    if stage == "env":
        items = env_items(harness)
    elif stage == "server":
        items = env_items(harness) + server_items(harness)
    else:
        items = env_items(harness) + device_items(harness)

    bad = 0
    for name, ok, fix in items:
        mark = "ĐẠT" if ok else "ĐỎ "
        tail = "" if ok else f"   -> {fix}"
        print(f"  {mark}  {name}{tail}")
        if not ok:
            bad += 1
    print(f"bootstrap {stage}: {len(items) - bad}/{len(items)} đạt")
    return 1 if bad else 0
