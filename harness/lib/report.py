"""Generated documents: TASKS.md, STATUS.md, gate reports, and task prompts."""
import os
import time

import adapters as A
import checks
import config
import memory
from models import STATUS_SHORT
import rules
import tasks as T


def _check_labels(harness) -> dict:
    labels = dict(checks.CORE_LABELS)
    labels.update(A.all_check_labels(getattr(harness, "adapters", None)))
    return labels


def format_check(chk: dict, labels: dict) -> str:
    fn = labels.get(chk["kind"])
    return fn(chk) if fn else f"check `{chk['kind']}`"


def phase_counts(harness, phase_key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for task in harness.tasks:
        if task["phase"] != phase_key:
            continue
        st = harness.status(task["id"])
        label = "hoãn" if task["defer"] and st == "todo" else STATUS_SHORT[st]
        counts[label] = counts.get(label, 0) + 1
    return counts


def _write_text(path: str, text: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf8", newline="\n") as f:
        f.write(text)
    return path


def task_block(task: dict, harness) -> str:
    labels = _check_labels(harness)
    deps = ", ".join(T.effective_deps(harness.tasks, task)) if not task["gate"] else "mọi task của phase"
    lines = [
        f"### {task['id']}: {task['name']}",
        "",
        "```task",
        f"ID: {task['id']}",
        f"Phase: {task['phase']}",
        f"Nhóm song song: {task['group']}",
        f"Cỡ: {task['size']}",
        f"Phụ thuộc: {deps or '-'}",
        f"Ý tưởng: {', '.join(task['ideas']) or '-'}",
        f"Sở hữu file: {', '.join(task['owns']) or '-'}",
        f"File mới: {', '.join(task['new']) or '-'}",
    ]
    if task.get("removes"):
        lines.append(f"Xoá hoặc chuyển đi: {', '.join(task['removes'])}")
    lines.append(f"Nguồn: {task['source'] or '-'}")
    if task["defer"]:
        lines.append(f"Hoãn: {task['defer']}")
    lines += ["```", "", f"- **Việc cần làm:** {task['work']}"]
    if task["avoid"]:
        lines.append(f"- **Không làm:** {task['avoid']}")
    lines.append("- **Tiêu chí chấp nhận và cách kiểm:**")
    for idx, crit in enumerate(task["criteria"], 1):
        how = "; ".join(format_check(k, labels) for k in crit["checks"]) or "**CHƯA CÓ CHECK**"
        lines.append(f"  {idx}. {crit['text']} → {how}")
    return "\n".join(lines)


def tasks_md(harness) -> str:
    miss = T.missing(harness.tasks)
    project_name = config.get(harness.cfg, "project_name")
    out = [
        f"# {project_name}: danh sách task",
        "",
        "File này sinh tự động bằng `run report` từ dữ liệu ở `harness/tasks/*.py`. Muốn đổi task thì sửa file dữ liệu rồi sinh lại, đừng sửa tay.",
        "",
        f"Hiện có {len(harness.tasks)} task trong {len(harness.phases)} phase. {len(miss)} tiêu chí chưa có check.",
        "",
        "## Thứ tự nhóm",
        "",
        "Task cùng nhóm không đụng file của nhau nên chạy song song được. Nhóm sau chờ nhóm trước.",
        "",
        "| Phase | Nhóm | Task |",
        "|---|---|---|",
    ]
    for phase in harness.phases:
        groups: dict[int, list[dict]] = {}
        for t in harness.tasks:
            if t["phase"] == phase["key"]:
                groups.setdefault(t["group"], []).append(t)
        for group_num in sorted(groups):
            members = ", ".join(f"{t['id']} ({t['size']})" for t in sorted(groups[group_num], key=lambda x: x["id"]))
            out.append(f"| {phase['key']} | {group_num} | {members} |")

    if harness.ideas:
        out += ["", "## Ý tưởng và task phủ nó", "", "| Mã | Ý tưởng | Task |", "|---|---|---|"]
        for code, info in sorted(harness.ideas.items()):
            who = ", ".join(t["id"] for t in harness.tasks if code in t["ideas"])
            if not who:
                who = "(bỏ: " + info.get("dropped", "") + ")"
            out.append(f"| {code} | {info['name']} | {who} |")

    for phase in harness.phases:
        armed_note = "" if phase.get("armed") else " **Phase này chưa armed: check sẽ viết sau cổng phase trước.**"
        out += ["", f"## {phase['key']}: {phase['name']}", "", phase["goal"], "", f"Cổng: {phase['gate']}{armed_note}", ""]
        phase_tasks = sorted((t for t in harness.tasks if t["phase"] == phase["key"]), key=lambda x: (x["group"], x["id"]))
        for t in phase_tasks:
            out += [task_block(t, harness), ""]
    return "\n".join(out) + "\n"


def status_md(harness) -> str:
    total = len(harness.tasks)
    done = sum(1 for t in harness.tasks if harness.status(t["id"]) == "integrated")
    project_name = config.get(harness.cfg, "project_name")
    out = [
        f"# {project_name}: bức tranh toàn cảnh",
        "",
        f"Sinh tự động bằng `run report` lúc {time.strftime('%Y-%m-%d %H:%M')}. Đừng sửa tay.",
        "",
        f"**{done}/{total} task đã tích hợp.** Chi tiết từng task ở `harness/TASKS.md`, cách chạy ở `harness/PLAN.md`.",
        "",
        "## Các phase",
        "",
        "| # | Phase | Mục tiêu | Xong | Đang làm | Chờ người | Đỏ/kẹt | Chưa | Hoãn | Check | Cổng |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for phase in harness.phases:
        c = phase_counts(harness, phase["key"])
        n = sum(c.values())
        gate = next((t for t in harness.tasks if t["phase"] == phase["key"] and t["gate"]), None)
        if gate:
            gst = harness.status(gate["id"])
            gate_txt = {"integrated": "đã duyệt", "pending-human": "chờ bạn duyệt", "todo": "chưa tới"}.get(gst, STATUS_SHORT[gst])
        else:
            gate_txt = "thiếu cổng"
        in_progress = c.get("đang", 0) + c.get("xanh", 0)
        red_stuck = c.get("đỏ", 0) + c.get("kẹt", 0)
        armed_txt = "sẵn sàng" if phase.get("armed") else "chưa viết"
        out.append(
            f"| {phase['order']} | **{phase['key']}** {phase['name']} | {phase['goal']} | "
            f"{c.get('xong', 0)}/{n} | {in_progress} | {c.get('chờ người', 0)} | {red_stuck} | "
            f"{c.get('chưa', 0)} | {c.get('hoãn', 0)} | {armed_txt} | {gate_txt} |"
        )

    debts = [
        (t, harness.state["tasks"][t["id"]].get("debt") or [])
        for t in harness.tasks
        if harness.state["tasks"].get(t["id"], {}).get("debt")
    ]
    waiting = [t for t in harness.tasks if harness.status(t["id"]) == "pending-human"]
    out += ["", "## Đang chờ bạn", ""]
    if not debts and not waiting:
        out.append("Không có gì.")
    for t in waiting:
        keys = harness.state["tasks"][t["id"]].get("last_check", {}).get("pending", [])
        out.append(f"- **{t['id']}** {t['name']}: chờ duyệt {', '.join(f'`{k}`' for k in keys)}")
    for t, keys in debts:
        notes = {k["key"]: k["note"] for c in t["criteria"] for k in c["checks"] if k["kind"] == "manual"}
        for k in keys:
            out.append(f"- **{t['id']}** (đã tích hợp, còn nợ) `{k}`: {notes.get(k, '')}")

    out += ["", "Cách duyệt: xem `harness/approvals/README.md`.", "", "## Việc mở được ngay", ""]
    ordered = sorted(harness.tasks, key=lambda t: (harness.phase(t["phase"])["order"], t["group"], t["id"]))
    ready = [t for t in ordered if harness.ready(t)[0]]
    out += [f"- {t['id']} [{t['size']}] {t['name']}" for t in ready[:12]] or ["Không có. Xem cột Check và Cổng ở bảng trên."]

    running = [t for t in harness.tasks if harness.status(t["id"]) in ("running", "red", "green", "escalated")]
    if running:
        out += ["", "## Đang mở", ""]
        out += [f"- {t['id']} ({STATUS_SHORT[harness.status(t['id'])]}) {t['name']}" for t in running]

    if harness.ideas:
        out += ["", "## Ý tưởng theo nhóm", "", "| Nhóm | Ý tưởng | Xong / tổng task |", "|---|---|---|"]
        by_group: dict[str, list[str]] = {}
        for code, info in harness.ideas.items():
            by_group.setdefault(info["group"], []).append(code)
        for group in sorted(by_group):
            codes = set(by_group[group])
            ts = [t for t in harness.tasks if set(t["ideas"]) & codes]
            fin = sum(1 for t in ts if harness.status(t["id"]) == "integrated")
            out.append(f"| {group} | {len(codes)} | {fin}/{len(ts)} |")

    audits = harness.state.get("audits", [])
    out += ["", "## Audit gần nhất", ""]
    if audits:
        last = audits[-1]
        red_txt = ": " + ", ".join(last["red"]) if last["red"] else ""
        out.append(f"{last['at']}: {last['tasks']} task, {len(last['red'])} hồi quy{red_txt}. Log: `{last['dir']}`")
    else:
        out.append("Chưa chạy audit.")
    out += ["", f"Bài học đã ghi: {len(rules.read(harness.dir))} (xem `harness/lessons.md`, luật sinh ra ở `harness/rules.gen.md`)."]
    return "\n".join(out) + "\n"


def gate_md(harness, phase_key: str) -> str:
    phase = harness.phase(phase_key)
    gate = next((t for t in harness.tasks if t["phase"] == phase_key and t["gate"]), None)
    if gate is None:
        raise SystemExit(f"phase {phase_key} chưa có task cổng")
    labels = _check_labels(harness)
    rec = harness.state["tasks"].get(gate["id"], {})
    out = [
        f"# Cổng {phase_key}: {phase['name']}",
        "",
        f"Sinh bằng `run gate {phase_key}` lúc {time.strftime('%Y-%m-%d %H:%M')}.",
        "",
        f"**Trạng thái cổng: {STATUS_SHORT[harness.status(gate['id'])]}.**",
        "",
        f"Mục tiêu của phase: {phase['goal']}",
        "",
        f"Điều kiện qua cổng: {phase['gate']}",
        "",
        "## 1. Tình trạng từng task",
        "",
        "| Task | Việc | Trạng thái | Commit | Nợ duyệt |",
        "|---|---|---|---|---|",
    ]
    members = sorted((t for t in harness.tasks if t["phase"] == phase_key and not t["gate"]), key=lambda x: (x["group"], x["id"]))
    for t in members:
        r = harness.state["tasks"].get(t["id"], {})
        st = "hoãn" if t["defer"] and harness.status(t["id"]) == "todo" else STATUS_SHORT[harness.status(t["id"])]
        legacy = " (trước harness)" if r.get("legacy") else ""
        commit = (r.get("commit") or "")[:8]
        debt = ", ".join(r.get("debt") or []) or "-"
        out.append(f"| {t['id']} | {t['name']} | {st}{legacy} | {commit} | {debt} |")

    out += ["", "## 2. Tiêu chí của cổng", "", "| Tiêu chí | Cách kiểm |", "|---|---|"]
    for crit in gate["criteria"]:
        how = "; ".join(format_check(k, labels) for k in crit["checks"])
        out.append(f"| {crit['text']} | {how} |")

    out += ["", "## 3. Cần bạn xem", ""]
    manual_items = [
        (t["id"], k)
        for t in harness.tasks
        if t["phase"] == phase_key
        for c in t["criteria"]
        for k in c["checks"]
        if k["kind"] == "manual"
    ]
    if manual_items:
        for tid, k in manual_items:
            dev = " (trên thiết bị)" if k.get("device") else ""
            out.append(f"- `{tid}` / `{k['key']}`{dev}: {k['note']}")
    else:
        out.append("Không có mục nào cần người.")

    if rec.get("last_check"):
        lc = rec["last_check"]
        out += ["", "## 4. Lần chạy cổng gần nhất", "", f"{lc['at']}: {lc['overall']}. Log: `{lc['dir']}`"]

    reviewer = config.get(harness.cfg, "reviewer")
    out += [
        "",
        "## 5. Cách duyệt",
        "",
        f"Sao mẫu `approval-request.json` thành `harness/approvals/{gate['id']}.json`, điền `reviewer` là `{reviewer}`, "
        "`date`, và `note` cho từng mục bạn đồng ý, rồi tự `git commit`. Sau đó chạy lại `post` cho cổng.",
    ]
    return "\n".join(out) + "\n"


def write_gate(harness, phase_key: str) -> str:
    return _write_text(os.path.join(harness.dir, "gates", phase_key, "REPORT.md"), gate_md(harness, phase_key))


def write_all(harness) -> list[str]:
    rules.gen(harness.dir)
    return [
        _write_text(os.path.join(harness.dir, "TASKS.md"), tasks_md(harness)),
        _write_text(os.path.join(harness.dir, "STATUS.md"), status_md(harness)),
    ]


def prompt(harness, task: dict) -> str:
    with open(os.path.join(harness.dir, "prompts", "task.md.tmpl"), encoding="utf8") as f:
        tmpl = f.read()

    rules_path = os.path.join(harness.dir, "rules.gen.md")
    gen = ""
    if os.path.isfile(rules_path):
        with open(rules_path, encoding="utf8") as f:
            gen = "".join(line for line in f if line.startswith("- "))

    labels = _check_labels(harness)
    checks_txt = "\n".join(
        f"- {format_check(k, labels)}"
        for crit in task["criteria"]
        for k in crit["checks"]
    )
    extra_allowed = config.get(harness.cfg, "always_allowed")
    always = "\n".join(
        "- `" + p.format(id=task["id"]) + "`"
        for p in list(T.ALWAYS_ALLOWED) + list(extra_allowed)
    )
    new_and_removes = list(task["new"]) + [f"{r} (xoá hoặc chuyển đi)" for r in task.get("removes") or []]
    mem_bundle = memory.build_task_memory_bundle(
        harness.root,
        harness.dir,
        harness.cfg,
        task,
        deps=T.effective_deps(harness.tasks, task),
        max_tokens=int((harness.cfg.get("memory") or {}).get("max_prompt_tokens", 850)),
    )
    fill = {
        "ID": task["id"],
        "TASK_BLOCK": task_block(task, harness),
        "RULES_GEN": gen or "(chưa có)",
        "MEMORY": mem_bundle,
        "OWNS": ", ".join(f"`{p}`" for p in task["owns"]) or "không",
        "NEW": ", ".join(f"`{p}`" for p in new_and_removes) or "không",
        "ALWAYS": always,
        "CHECKS": checks_txt or "(chưa có check)",
        "FORBIDDEN": ", ".join(f"`{p}`" for p in T.FORBIDDEN),
        "PROJECT": config.get(harness.cfg, "project_name"),
        "ROOT": harness.root,
        "BRANCH": config.get(harness.cfg, "branch"),
        "REVIEWER": config.get(harness.cfg, "reviewer"),
        "DEVICE": config.get(harness.cfg, "device_name"),
    }
    for key, value in fill.items():
        tmpl = tmpl.replace("{{" + key + "}}", value)
    return tmpl
