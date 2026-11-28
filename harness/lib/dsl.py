"""Small vocabulary for writing task data files (harness/tasks/*.py). Data only, no side effects."""

SIZES = ("S", "M", "L")


def T(id, name, phase, group, size, *, deps=(), owns=(), new=(), removes=(), ideas=(), work="", avoid="",
      criteria=(), source="", defer=None, gate=False, agent="general-purpose"):
    """owns: existing files the task edits. new: files it creates. removes: files it deletes or moves away
    (a move is removes=[old] + new=[new]); they need not exist once the task is done."""
    return {
        "id": id, "name": name, "phase": phase, "group": group, "size": size,
        "deps": list(deps), "owns": list(owns), "new": list(new), "removes": list(removes), "ideas": list(ideas),
        "work": work.strip(), "avoid": avoid.strip(), "criteria": list(criteria),
        "source": source, "defer": defer, "gate": gate, "agent": agent,
    }


def C(text, *checks):
    """One acceptance criterion and the checks that prove it. No checks = MISSING."""
    return {"text": text.strip(), "checks": list(checks)}


def ut(assembly, *names, platform="PlayMode", category=None, server=False):
    """Unity tests that must exist and pass. server=True: needs the local SpacetimeDB server."""
    return {"kind": "unity_test", "assembly": assembly, "names": list(names), "platform": platform,
            "category": category, "server": server}


def et(assembly, *names):
    return ut(assembly, *names, platform="EditMode")


def dt(project, *names, server=False, filter=None, timeout=None):
    """dotnet tests (pure rules or server integration) that must exist and pass.
    filter: `dotnet test --filter` expression (long suites such as net-soak run only what the check names)."""
    chk = {"kind": "dotnet_test", "project": project, "names": list(names), "server": server}
    if filter:
        chk["filter"] = filter
    if timeout:
        chk["timeout"] = timeout
    return chk


# ---- Unity + SpacetimeDB adapter (see docs/09_unity.md); unused by other stacks.

def server_build(module="Server/Game.Server"):
    return {"kind": "server_build", "module": module}


def bindings(module="Server/Game.Server", out="Assets/_Project/Net/Generated", namespace="Game.Net.Generated"):
    return {"kind": "bindings", "module": module, "out": out, "namespace": namespace}


def bots(threshold, **args):
    """BotSwarm run compared with a named entry in thresholds.json."""
    return {"kind": "bots", "threshold": threshold, "args": args}


def doc(path, *contains):
    """A written deliverable: the file exists and holds these headings or phrases."""
    return {"kind": "doc", "path": path, "contains": list(contains)}


def cmd(run, *, name=None, cwd=None, timeout=1800, expect=None):
    """Any command must exit 0: cmd("npm test"), cmd(["pytest", "-q", "tests/test_cart.py"], name="cart").
    expect: text that must also be in the output (e.g. a test name, so a test that does not exist cannot pass)."""
    chk = {"kind": "cmd", "run": run, "timeout": timeout}
    for k, v in (("name", name), ("cwd", cwd), ("expect", expect)):
        if v:
            chk[k] = v
    return chk


def manual(key, note):
    """Needs a person. Pending (exit 3) until harness/approvals/<TASK>.json approves this key."""
    return {"kind": "manual", "key": key, "note": note}


def device(key, note):
    """Needs the device (headset, phone; config device_name). Pending until measured on device and approved like manual."""
    return {"kind": "manual", "key": key, "note": note, "device": True}


def clip(path, min_seconds, note=""):
    """A recorded video of the feature working (Captures/Tasks/<TASK>/*.mp4, made by an Explicit recording test)."""
    return {"kind": "clip", "path": path, "min_seconds": min_seconds, "note": note}


def audit_phase(phase):
    """Gate criterion: every integrated task of the phase is still green."""
    return {"kind": "audit_phase", "phase": phase}


def env(stage):
    """The environment itself is the deliverable (tools installed, server answering)."""
    return {"kind": "env", "stage": stage}


def regress():
    """The existing gameplay test suite still has every test and every test passes."""
    return {"kind": "regress"}


def brief(id, name, phase, group, size, ideas, work, *criteria, deps=(), defer=None, source=""):
    """A task of a phase whose checks are not written yet: criteria are stated, checks come at HW-<phase>."""
    return T(id, name, phase, group, size, deps=deps, ideas=ideas, work=work, defer=defer, source=source,
             criteria=[c if isinstance(c, dict) else C(c) for c in criteria])


def gate_task(phase, group, text, *extra):
    """The phase gate: the phase is still green, and the reviewer accepts it."""
    return T(f"T-{phase}-GATE", f"Cổng {phase}", phase, group, "S", gate=True,
             work=f"Chạy audit của phase, sinh báo cáo cổng (run.ps1 gate {phase}), gom mục cần người duyệt xem.",
             criteria=[C("Mọi task đã tích hợp của phase vẫn xanh", audit_phase(phase)), *extra,
                       C(text, manual("gate", text))])
