"""Loads task data from harness/tasks/*.py and checks it. No state here."""
import importlib.util
import os
import re

from globs import overlaps, match_any, norm

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
ROOT = os.path.dirname(HARNESS)
TASK_DIR = os.path.join(HARNESS, "tasks")
ID_RE = re.compile(r"^T-[A-Z0-9]+-(\d{2,3}|GATE)$")   # three digits once a phase passes 99 (T-LAB-100); ids sort inside a group only

# Paths any task may write besides its own files.
ALWAYS_ALLOWED = [
    "harness/results/{id}.md",
    "harness/state.json",
    "harness/STATUS.md", "harness/rules.gen.md", "harness/lessons.md",   # written by harness commands
]
# Project paths every task may write too (config "always_allowed"); set by the machine when it loads the config.
EXTRA_ALLOWED = []
# Paths no task may touch: only the coordinator (harness work) or the reviewer (approvals) changes them.
FORBIDDEN = [
    "harness/approvals/**", "harness/thresholds.json", "harness/baseline/**",
    "harness/lib/**", "harness/tasks/**", "harness/TASKS.md",
]


def load(task_dir=TASK_DIR):
    """Returns (phases, ideas, tasks). Each data file defines PHASE (dict) and TASKS (list), optionally IDEAS."""
    phases, ideas, tasks, patches = [], {}, [], {}
    for name in sorted(os.listdir(task_dir)):
        if not name.endswith(".py") or name.startswith("_"):
            continue
        spec = importlib.util.spec_from_file_location("taskdata_" + name[:-3], os.path.join(task_dir, name))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if hasattr(mod, "PHASE"):
            phases.append(mod.PHASE)
        ideas.update(getattr(mod, "IDEAS", {}))
        tasks.extend(getattr(mod, "TASKS", []))
        patches.update(getattr(mod, "PATCH", {}))
    apply_patches(tasks, patches)
    phases.sort(key=lambda p: p["order"])
    return phases, ideas, tasks


def apply_patches(tasks, patches):
    """PATCH = {id: {"work": "...appended...", "defer": "reason" | None, "criteria": [C(...)], "owns": [...]}} from any data file.
    Lets a later plan amend a task written in another file without rewriting it."""
    ids = by_id(tasks)
    for tid, p in patches.items():
        t = ids.get(tid)
        if t is None:
            raise KeyError(f"PATCH cho {tid}: không có task này")
        if p.get("work"):
            t["work"] = (t["work"] + "\n" + p["work"].strip()).strip()
        if "defer" in p:
            t["defer"] = p["defer"]
        if p.get("owns"):   # e.g. a gate fixing a regression its own audit found
            t["owns"] = list(t.get("owns") or []) + list(p["owns"])
        t["criteria"] = t["criteria"] + list(p.get("criteria", []))


def by_id(tasks):
    return {t["id"]: t for t in tasks}


def phase_of(phases, key):
    for p in phases:
        if p["key"] == key:
            return p
    return None


def missing(tasks, scope=None):
    """Criteria without any check. scope: phase key or None for all."""
    out = []
    for t in tasks:
        if scope and t["phase"] != scope:
            continue
        for i, c in enumerate(t["criteria"]):
            if not c["checks"]:
                out.append((t["id"], i + 1, c["text"]))
    return out


def problems(phases, ideas, tasks, root=ROOT):
    """Everything wrong with the task data. Empty list = data is sound."""
    out = []
    ids = by_id(tasks)
    if len(ids) != len(tasks):
        seen = set()
        for t in tasks:
            if t["id"] in seen:
                out.append(f"{t['id']}: mã trùng")
            seen.add(t["id"])
    phase_keys = {p["key"] for p in phases}
    order = {p["key"]: p["order"] for p in phases}

    for t in tasks:
        tid = t["id"]
        if not ID_RE.match(tid):
            out.append(f"{tid}: mã sai dạng (T-<PHASE>-<NN> hoặc T-<PHASE>-GATE)")
        if t["phase"] not in phase_keys:
            out.append(f"{tid}: phase '{t['phase']}' không có")
            continue
        if not tid.startswith(f"T-{t['phase']}-"):
            out.append(f"{tid}: mã không khớp phase {t['phase']}")
        if t["size"] not in ("S", "M", "L"):
            out.append(f"{tid}: cỡ '{t['size']}' (chỉ S, M, L; lớn hơn thì chia nhỏ)")
        if not t["criteria"]:
            out.append(f"{tid}: không có tiêu chí chấp nhận")
        if not t["work"]:
            out.append(f"{tid}: thiếu Việc cần làm")
        for d in t["deps"]:
            if d not in ids:
                out.append(f"{tid}: phụ thuộc {d} không có")
                continue
            dep = ids[d]
            earlier = (order[dep["phase"]], dep["group"]) < (order[t["phase"]], t["group"])
            if not earlier:
                out.append(f"{tid}: phụ thuộc {d} phải ở nhóm trước")
        for p in touched(t):
            if match_any(p.replace("**", "x").replace("*", "x"), FORBIDDEN):
                out.append(f"{tid}: không được sở hữu đường dẫn cấm {p}")
        for idea in t["ideas"]:
            if idea not in ideas:
                out.append(f"{tid}: ý tưởng '{idea}' chưa khai trong IDEAS")
        for c in t["criteria"]:
            for chk in c["checks"]:
                if chk.get("kind") == "manual" and not chk.get("key"):
                    out.append(f"{tid}: check manual thiếu key")

    # Two tasks of one group may run side by side, so they must not share files.
    groups = {}
    for t in tasks:
        groups.setdefault((t["phase"], t["group"]), []).append(t)
    for (phase, group), members in sorted(groups.items()):
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                hit = overlaps(touched(a), touched(b))
                if hit:
                    out.append(f"{a['id']} và {b['id']} cùng nhóm {phase}/{group} đụng file: {hit[0][0]} ~ {hit[0][1]}")

    # A file a task edits must already exist or be created by an earlier task.
    created = []
    for t in sorted(tasks, key=lambda t: (order.get(t["phase"], 0), t["group"])):
        for p in t["owns"]:
            if "*" in p or "?" in p:
                continue
            exists = os.path.exists(os.path.join(root, norm(p)))
            if not exists and not any(match_any(p, [n]) for n in created):
                out.append(f"{t['id']}: sở hữu {p} nhưng file chưa có và chưa task nào trước đó tạo")
        created.extend(t["new"])

    # Every idea has a task; every phase has exactly one gate that depends on the rest of the phase.
    used = {i for t in tasks for i in t["ideas"]}
    for idea, info in sorted(ideas.items()):
        if idea not in used and not info.get("dropped"):
            out.append(f"ý tưởng {idea} ({info['name']}) chưa có task nào")
    for p in phases:
        gates = [t for t in tasks if t["phase"] == p["key"] and t["gate"]]
        if len(gates) != 1:
            out.append(f"phase {p['key']}: cần đúng một task cổng, đang có {len(gates)}")
            continue
        gate = gates[0]
        others = [t for t in tasks if t["phase"] == p["key"] and not t["gate"] and not t["defer"]]
        if any(t["group"] >= gate["group"] for t in others):
            out.append(f"{gate['id']}: cổng phải ở nhóm cuối của phase")
    return out


def effective_deps(tasks, task):
    """A gate depends on every non-deferred task of its phase."""
    deps = list(task["deps"])
    if task["gate"]:
        deps += [t["id"] for t in tasks if t["phase"] == task["phase"] and not t["gate"] and not t["defer"]]
    return sorted(set(deps))


def touched(task):
    """Every path the task may change: edits, new files, and files it deletes or moves away."""
    return task["owns"] + task["new"] + task.get("removes", [])


def allowed_paths(task):
    extra = [f"harness/gates/{task['phase']}/**"] if task["gate"] else []
    return touched(task) + [p.format(id=task["id"]) for p in ALWAYS_ALLOWED + list(EXTRA_ALLOWED)] + extra
