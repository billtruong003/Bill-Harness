"""Compact DSL for declaring phases, tasks, criteria, and checks in harness/tasks/*.py."""

SIZES = ("S", "M", "L")


def T(
    id,
    name,
    phase,
    group,
    size,
    *,
    deps=(),
    owns=(),
    new=(),
    removes=(),
    ideas=(),
    work="",
    avoid="",
    criteria=(),
    source="",
    defer=None,
    gate=False,
    agent="general-purpose",
):
    """Declares one task. owns: edited files; new: created files; removes: deleted/moved files."""
    return {
        "id": id,
        "name": name,
        "phase": phase,
        "group": group,
        "size": size,
        "deps": list(deps),
        "owns": list(owns),
        "new": list(new),
        "removes": list(removes),
        "ideas": list(ideas),
        "work": work.strip(),
        "avoid": avoid.strip(),
        "criteria": list(criteria),
        "source": source,
        "defer": defer,
        "gate": gate,
        "agent": agent,
    }


def C(text, *checks):
    """One acceptance criterion and the checks proving it. No checks = MISSING."""
    return {"text": text.strip(), "checks": list(checks)}


# ---- Core checks (all stacks)

def cmd(run, *, name=None, cwd=None, timeout=1800, expect=None, tier="fast", flaky_retry=False):
    """Runs a shell/exec command; exit 0 passes. expect requires substring in output.

    tier: 'fast' (every task post), 'group' (audit & gate), or 'full' (gate only).
    """
    chk = {"kind": "cmd", "run": run, "timeout": timeout}
    for key, val in (("name", name), ("cwd", cwd), ("expect", expect)):
        if val:
            chk[key] = val
    if tier != "fast":
        chk["tier"] = tier
    if flaky_retry:
        chk["flaky_retry"] = True
    return chk


def doc(path, *contains):
    """Checks that a file exists and contains all required phrases/headings."""
    return {"kind": "doc", "path": path, "contains": list(contains)}


def manual(key, note):
    """Human sign-off check. Pending (exit 3) until approved in harness/approvals/<ID>.json."""
    return {"kind": "manual", "key": key, "note": note}


def device(key, note):
    """Hardware-verified human sign-off check."""
    return {"kind": "manual", "key": key, "note": note, "device": True}


def clip(path, min_seconds, note=""):
    """Recorded video clip newer than task start and at least min_seconds long."""
    return {"kind": "clip", "path": path, "min_seconds": min_seconds, "note": note}


def audit_phase(phase):
    """Gate check: every integrated task of the phase must still pass."""
    return {"kind": "audit_phase", "phase": phase}


def env(stage):
    """Environment bootstrap check for the given stage (env, server, device)."""
    return {"kind": "env", "stage": stage}


def brief(id, name, phase, group, size, ideas, work, *criteria, deps=(), defer=None, source=""):
    """Task in an unarmed phase: criteria stated, checks added before arming."""
    return T(
        id,
        name,
        phase,
        group,
        size,
        deps=deps,
        ideas=ideas,
        work=work,
        defer=defer,
        source=source,
        criteria=[c if isinstance(c, dict) else C(c) for c in criteria],
    )


def gate_task(phase, group, text, *extra):
    """Standard phase gate: audits the entire phase and requires reviewer sign-off."""
    return T(
        f"T-{phase}-GATE",
        f"Cổng {phase}",
        phase,
        group,
        "S",
        gate=True,
        work=f"Chạy audit của phase, sinh báo cáo cổng (run gate {phase}), gom mục cần người duyệt xem.",
        criteria=[
            C("Mọi task đã tích hợp của phase vẫn xanh", audit_phase(phase)),
            *extra,
            C(text, manual("gate", text)),
        ],
    )


# ---- Adapter helpers (Unity & SpacetimeDB; see docs/vi/10-unity.md)

def ut(assembly, *names, platform="PlayMode", category=None, server=False):
    """Unity tests that must exist and pass."""
    return {
        "kind": "unity_test",
        "assembly": assembly,
        "names": list(names),
        "platform": platform,
        "category": category,
        "server": server,
    }


def et(assembly, *names):
    return ut(assembly, *names, platform="EditMode")


def dt(project, *names, server=False, filter=None, timeout=None):
    """Dotnet tests that must exist and pass."""
    chk = {"kind": "dotnet_test", "project": project, "names": list(names), "server": server}
    if filter:
        chk["filter"] = filter
    if timeout:
        chk["timeout"] = timeout
    return chk


def regress():
    """Unity regression baseline check."""
    return {"kind": "regress"}


def server_build(module="Server/Game.Server"):
    return {"kind": "server_build", "module": module}


def bindings(module="Server/Game.Server", out="Assets/_Project/Net/Generated", namespace="Game.Net.Generated"):
    return {"kind": "bindings", "module": module, "out": out, "namespace": namespace}


def bots(threshold, **args):
    """BotSwarm load test checked against harness/thresholds.json."""
    return {"kind": "bots", "threshold": threshold, "args": args}


def playwright(spec="", *, project=None, grep=None, timeout=600):
    """Playwright E2E test check (requires the playwright adapter)."""
    chk = {"kind": "playwright", "spec": spec, "timeout": timeout}
    if project:
        chk["project"] = project
    if grep:
        chk["grep"] = grep
    return chk
