"""Loads and validates task definitions from harness/tasks/*.py. Pure data, no state."""
import importlib.util
import os
import re
from typing import Any, Iterable

from globs import match_any, norm, overlaps

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
ROOT = os.path.dirname(HARNESS)
TASK_DIR = os.path.join(HARNESS, "tasks")
ID_RE = re.compile(r"^T-[A-Z0-9]+-(\d{2,3}|GATE)$")

ALWAYS_ALLOWED = [
    "harness/results/{id}.md",
    "harness/state.json",
    "harness/STATUS.md",
    "harness/rules.gen.md",
    "harness/lessons.md",
    "harness/MORNING_BRIEF.md",
    "harness/memory/index.db*",
]

FORBIDDEN = [
    "harness/approvals/**",
    "harness/thresholds.json",
    "harness/baseline/**",
    "harness/lib/**",
    "harness/tasks/**",
    "harness/TASKS.md",
    "harness/quarantine.json",
]


def load(task_dir: str = TASK_DIR) -> tuple[list[dict], dict, list[dict]]:
    """Loads (phases, ideas, tasks) from sorted harness/tasks/*.py files."""
    phases: list[dict] = []
    ideas: dict[str, dict] = {}
    tasks: list[dict] = []
    patches: dict[str, list[dict]] = {}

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
        for tid, patch in getattr(mod, "PATCH", {}).items():
            patches.setdefault(tid, []).append(patch)

    apply_patches(tasks, patches)
    phases.sort(key=lambda p: p["order"])
    return phases, ideas, tasks


def apply_patches(tasks: list[dict], patches: dict[str, Any]) -> None:
    """Applies one or multiple PATCH entries per task ID without silently overwriting earlier ones."""
    ids = by_id(tasks)
    for tid, entry in patches.items():
        task = ids.get(tid)
        if task is None:
            raise KeyError(f"PATCH cho {tid}: không có task này")
        patch_list = entry if isinstance(entry, list) else [entry]
        for patch in patch_list:
            if patch.get("work"):
                task["work"] = (task["work"] + "\n" + patch["work"].strip()).strip()
            if "defer" in patch:
                task["defer"] = patch["defer"]
            if patch.get("owns"):
                task["owns"] = list(task.get("owns") or []) + list(patch["owns"])
            if patch.get("criteria"):
                task["criteria"] = task["criteria"] + list(patch["criteria"])


def by_id(tasks: Iterable[dict]) -> dict[str, dict]:
    return {t["id"]: t for t in tasks}


def phase_of(phases: Iterable[dict], key: str) -> dict | None:
    for p in phases:
        if p["key"] == key:
            return p
    return None


def missing(tasks: Iterable[dict], scope: str | None = None) -> list[tuple[str, int, str]]:
    """Lists (task_id, criterion_index, text) for criteria without any check."""
    out: list[tuple[str, int, str]] = []
    for t in tasks:
        if scope and t["phase"] != scope:
            continue
        for i, crit in enumerate(t["criteria"]):
            if not crit["checks"]:
                out.append((t["id"], i + 1, crit["text"]))
    return out


def _check_duplicate_ids(tasks: list[dict]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for t in tasks:
        if t["id"] in seen:
            out.append(f"{t['id']}: mã trùng")
        seen.add(t["id"])
    return out


def _check_task_fields(
    tasks: list[dict],
    ids: dict[str, dict],
    phase_keys: set[str],
    order: dict[str, int],
    ideas: dict[str, dict],
) -> list[str]:
    out: list[str] = []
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

        for dep_id in t["deps"]:
            if dep_id not in ids:
                out.append(f"{tid}: phụ thuộc {dep_id} không có")
                continue
            dep = ids[dep_id]
            earlier = (order[dep["phase"]], dep["group"]) < (order[t["phase"]], t["group"])
            if not earlier:
                out.append(f"{tid}: phụ thuộc {dep_id} phải ở nhóm trước")

        for path in touched(t):
            sample = path.replace("**", "x").replace("*", "x")
            if match_any(sample, FORBIDDEN):
                out.append(f"{tid}: không được sở hữu đường dẫn cấm {path}")

        for idea in t["ideas"]:
            if idea not in ideas:
                out.append(f"{tid}: ý tưởng '{idea}' chưa khai trong IDEAS")

        for crit in t["criteria"]:
            for chk in crit["checks"]:
                if chk.get("kind") == "manual" and not chk.get("key"):
                    out.append(f"{tid}: check manual thiếu key")
    return out


def _check_group_overlaps(tasks: list[dict]) -> list[str]:
    groups: dict[tuple[str, int], list[dict]] = {}
    for t in tasks:
        groups.setdefault((t["phase"], t["group"]), []).append(t)

    out: list[str] = []
    for (phase, group), members in sorted(groups.items()):
        for i, first in enumerate(members):
            for second in members[i + 1 :]:
                hit = overlaps(touched(first), touched(second))
                if hit:
                    out.append(
                        f"{first['id']} và {second['id']} cùng nhóm {phase}/{group} "
                        f"đụng file: {hit[0][0]} ~ {hit[0][1]}"
                    )
    return out


def _check_owned_files_exist(tasks: list[dict], order: dict[str, int], root: str) -> list[str]:
    created: list[str] = []
    out: list[str] = []
    ordered = sorted(tasks, key=lambda t: (order.get(t["phase"], 0), t["group"]))
    for t in ordered:
        for path in t["owns"]:
            if "*" in path or "?" in path:
                continue
            exists = os.path.exists(os.path.join(root, norm(path)))
            if not exists and not any(match_any(path, [c]) for c in created):
                out.append(f"{t['id']}: sở hữu {path} nhưng file chưa có và chưa task nào trước đó tạo")
        created.extend(t["new"])
    return out


def _check_ideas_and_gates(phases: list[dict], ideas: dict[str, dict], tasks: list[dict]) -> list[str]:
    out: list[str] = []
    if ideas:
        used = {idea for t in tasks for idea in t["ideas"]}
        for code, info in sorted(ideas.items()):
            if code not in used and not info.get("dropped"):
                out.append(f"ý tưởng {code} ({info['name']}) chưa có task nào")

    for phase in phases:
        gates = [t for t in tasks if t["phase"] == phase["key"] and t["gate"]]
        if len(gates) != 1:
            out.append(f"phase {phase['key']}: cần đúng một task cổng, đang có {len(gates)}")
            continue
        gate = gates[0]
        others = [t for t in tasks if t["phase"] == phase["key"] and not t["gate"] and not t["defer"]]
        if any(t["group"] >= gate["group"] for t in others):
            out.append(f"{gate['id']}: cổng phải ở nhóm cuối của phase")
    return out


def problems(phases: list[dict], ideas: dict[str, dict], tasks: list[dict], root: str = ROOT) -> list[str]:
    """Returns all validation errors in task definitions. Empty list means sound."""
    ids = by_id(tasks)
    phase_keys = {p["key"] for p in phases}
    order = {p["key"]: p["order"] for p in phases}
    out = _check_duplicate_ids(tasks)
    out += _check_task_fields(tasks, ids, phase_keys, order, ideas)
    out += _check_group_overlaps(tasks)
    out += _check_owned_files_exist(tasks, order, root)
    out += _check_ideas_and_gates(phases, ideas, tasks)
    return out


def effective_deps(tasks: list[dict], task: dict) -> list[str]:
    """A gate automatically depends on every non-deferred task of its phase."""
    deps = list(task["deps"])
    if task["gate"]:
        deps += [
            t["id"]
            for t in tasks
            if t["phase"] == task["phase"] and not t["gate"] and not t["defer"]
        ]
    return sorted(set(deps))


def touched(task: dict) -> list[str]:
    """Every path pattern a task owns, creates, or removes."""
    return list(task["owns"]) + list(task["new"]) + list(task.get("removes") or [])


def allowed_paths(task: dict, extra_allowed: Iterable[str] = ()) -> list[str]:
    extra = [f"harness/gates/{task['phase']}/**"] if task["gate"] else []
    always = [p.format(id=task["id"]) for p in list(ALWAYS_ALLOWED) + list(extra_allowed)]
    return touched(task) + always + extra
