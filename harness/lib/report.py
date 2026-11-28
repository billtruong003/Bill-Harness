"""Generated documents: TASKS.md (from task data), STATUS.md (the big picture), gate reports, agent prompts."""
import os
import time

import machine
import project
import rules
import tasks as T

CHECK_LABEL = {
    "unity_test": lambda c: f"test Unity {c['platform']} `{c['assembly']}`" + (": " + ", ".join(f"`{n}`" for n in c["names"]) if c["names"] else " (cả bộ)") + (" (cần server)" if c.get("server") else ""),
    "dotnet_test": lambda c: f"test .NET `{c['project']}`: " + ", ".join(f"`{n}`" for n in c["names"]) + (" (cần server)" if c.get("server") else ""),
    "server_build": lambda c: f"module `{c['module']}` build được",
    "bindings": lambda c: "code client sinh ra khớp module",
    "bots": lambda c: f"bot đo tải, ngưỡng `{c['threshold']}`",
    "doc": lambda c: f"tài liệu `{c['path']}`" + (" có: " + ", ".join(c["contains"]) if c["contains"] else ""),
    "manual": lambda c: ("đo trên thiết bị, người duyệt xác nhận" if c.get("device") else "người duyệt xác nhận") + f" (`{c['key']}`): {c['note']}",
    "cmd": lambda c: f"lệnh `{c['run'] if isinstance(c['run'], str) else ' '.join(c['run'])}` thoát 0" + (f", output có `{c['expect']}`" if c.get("expect") else ""),
    "audit_phase": lambda c: f"audit mọi task của phase {c['phase']}",
    "env": lambda c: f"môi trường `{c['stage']}` đạt (bootstrap)",
    "regress": lambda c: "bộ test gameplay cũ không mất, không hỏng test nào",
    "clip": lambda c: f"clip `{c['path']}` ≥ {c['min_seconds']} s" + (f": {c['note']}" if c.get("note") else ""),
}


def _w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf8", newline="\n") as f:
        f.write(text)
    return path


def task_block(t, h):
    deps = ", ".join(T.effective_deps(h.tasks, t)) if not t["gate"] else "mọi task của phase"
    lines = [f"### {t['id']}: {t['name']}", "", "```task",
             f"ID: {t['id']}", f"Phase: {t['phase']}", f"Nhóm song song: {t['group']}", f"Cỡ: {t['size']}",
             f"Phụ thuộc: {deps or '-'}", f"Ý tưởng: {', '.join(t['ideas']) or '-'}",
             f"Sở hữu file: {', '.join(t['owns']) or '-'}", f"File mới: {', '.join(t['new']) or '-'}",
             *([f"Xoá hoặc chuyển đi: {', '.join(t['removes'])}"] if t.get("removes") else []),
             f"Nguồn: {t['source'] or '-'}"]
    if t["defer"]:
        lines.append(f"Hoãn: {t['defer']}")
    lines += ["```", "", f"- **Việc cần làm:** {t['work']}"]
    if t["avoid"]:
        lines.append(f"- **Không làm:** {t['avoid']}")
    lines.append("- **Tiêu chí chấp nhận và cách kiểm:**")
    for i, c in enumerate(t["criteria"], 1):
        how = "; ".join(CHECK_LABEL[k["kind"]](k) for k in c["checks"]) or "**CHƯA CÓ CHECK**"
        lines.append(f"  {i}. {c['text']} → {how}")
    return "\n".join(lines)


def tasks_md(h):
    miss = T.missing(h.tasks)
    out = [f"# {project.get(h.cfg, 'project_name')}: danh sách task", "",
           "File này sinh tự động bằng `harness/run.ps1 report` từ dữ liệu ở `harness/tasks/*.py`. Muốn đổi task thì sửa file dữ liệu rồi sinh lại, đừng sửa tay.",
           "Bộ sinh tự kiểm: mã không trùng, phụ thuộc ở nhóm trước, hai task cùng nhóm không đụng chung file, file được sở hữu phải có sẵn hoặc do task trước tạo, mọi ý tưởng có task, mỗi phase có đúng một cổng.", "",
           f"Hiện có {len(h.tasks)} task trong {len(h.phases)} phase, {len(h.ideas)} ý tưởng. {len(miss)} tiêu chí chưa có check (đều thuộc phase chưa armed).", "",
           "## Thứ tự nhóm", "", "Task cùng nhóm không đụng file của nhau nên chạy song song được. Nhóm sau chờ nhóm trước.", "",
           "| Phase | Nhóm | Task |", "|---|---|---|"]
    for p in h.phases:
        groups = {}
        for t in h.tasks:
            if t["phase"] == p["key"]:
                groups.setdefault(t["group"], []).append(t)
        for g in sorted(groups):
            out.append(f"| {p['key']} | {g} | " + ", ".join(f"{t['id']} ({t['size']})" for t in sorted(groups[g], key=lambda t: t["id"])) + " |")
    out += ["", "## Ý tưởng và task phủ nó", "", "| Mã | Ý tưởng | Task |", "|---|---|---|"]
    for code, info in sorted(h.ideas.items()):
        who = ", ".join(t["id"] for t in h.tasks if code in t["ideas"]) or ("(bỏ: " + info.get("dropped", "") + ")")
        out.append(f"| {code} | {info['name']} | {who} |")
    for p in h.phases:
        out += ["", f"## {p['key']}: {p['name']}", "", p["goal"], "",
                f"Cổng: {p['gate']}" + ("" if p.get("armed") else " **Phase này chưa armed: tiêu chí đã có, check sẽ viết sau cổng của phase trước.**"), ""]
        for t in sorted((t for t in h.tasks if t["phase"] == p["key"]), key=lambda t: (t["group"], t["id"])):
            out += [task_block(t, h), ""]
    return "\n".join(out) + "\n"


def status_md(h):
    total = len(h.tasks)
    done = sum(1 for t in h.tasks if h.status(t["id"]) == "integrated")
    out = [f"# {project.get(h.cfg, 'project_name')}: bức tranh toàn cảnh", "",
           f"Sinh tự động bằng `harness/run.ps1 report` lúc {time.strftime('%Y-%m-%d %H:%M')}. Đừng sửa tay.", "",
           f"**{done}/{total} task đã tích hợp.** Chi tiết từng task ở `harness/TASKS.md`, cách chạy ở `harness/PLAN.md`.", "",
           "## Các phase", "",
           "| # | Phase | Mục tiêu | Xong | Đang làm | Chờ người | Đỏ/kẹt | Chưa | Hoãn | Check | Cổng |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for p in h.phases:
        c = machine.counts(h, p["key"])
        n = sum(c.values())
        gate = next(t for t in h.tasks if t["phase"] == p["key"] and t["gate"])
        gst = h.status(gate["id"])
        gate_txt = {"integrated": "đã duyệt", "pending-human": "chờ bạn duyệt", "todo": "chưa tới"}.get(gst, machine.SHORT[gst])
        out.append(f"| {p['order']} | **{p['key']}** {p['name']} | {p['goal']} | {c.get('xong', 0)}/{n} | {c.get('đang', 0) + c.get('xanh', 0)} | "
                   f"{c.get('chờ người', 0)} | {c.get('đỏ', 0) + c.get('kẹt', 0)} | {c.get('chưa', 0)} | {c.get('hoãn', 0)} | "
                   f"{'sẵn sàng' if p.get('armed') else 'chưa viết'} | {gate_txt} |")

    debts = [(t, h.state["tasks"][t["id"]].get("debt") or []) for t in h.tasks if h.state["tasks"].get(t["id"], {}).get("debt")]
    waiting = [t for t in h.tasks if h.status(t["id"]) == "pending-human"]
    out += ["", "## Đang chờ bạn", ""]
    if not debts and not waiting:
        out.append("Không có gì.")
    for t in waiting:
        keys = h.state["tasks"][t["id"]].get("last_check", {}).get("pending", [])
        out.append(f"- **{t['id']}** {t['name']}: chờ duyệt {', '.join(f'`{k}`' for k in keys)}")
    for t, keys in debts:
        notes = {k["key"]: k["note"] for c in t["criteria"] for k in c["checks"] if k["kind"] == "manual"}
        for k in keys:
            out.append(f"- **{t['id']}** (đã tích hợp, còn nợ) `{k}`: {notes.get(k, '')}")
    out += ["", "Cách duyệt: xem `harness/approvals/README.md`.", "", "## Việc mở được ngay", ""]
    ready = [t for t in sorted(h.tasks, key=lambda t: (h.phase(t["phase"])["order"], t["group"], t["id"])) if h.ready(t)[0]]
    out += [f"- {t['id']} [{t['size']}] {t['name']}" for t in ready[:12]] or ["Không có. Xem cột Check và Cổng ở bảng trên."]
    running = [t for t in h.tasks if h.status(t["id"]) in ("running", "red", "green", "escalated")]
    if running:
        out += ["", "## Đang mở", ""] + [f"- {t['id']} ({machine.SHORT[h.status(t['id'])]}) {t['name']}" for t in running]

    out += ["", "## Ý tưởng theo nhóm", "", "| Nhóm | Ý tưởng | Xong / tổng task |", "|---|---|---|"]
    by_group = {}
    for code, info in h.ideas.items():
        by_group.setdefault(info["group"], []).append(code)
    for group in sorted(by_group):
        codes = sorted(by_group[group])
        ts = [t for t in h.tasks if set(t["ideas"]) & set(codes)]
        fin = sum(1 for t in ts if h.status(t["id"]) == "integrated")
        out.append(f"| {group} | {len(codes)} | {fin}/{len(ts)} |")

    audits = h.state.get("audits", [])
    out += ["", "## Audit gần nhất", ""]
    if audits:
        a = audits[-1]
        out.append(f"{a['at']}: {a['tasks']} task, {len(a['red'])} hồi quy" + (": " + ", ".join(a["red"]) if a["red"] else "") + f". Log: `{a['dir']}`")
    else:
        out.append("Chưa chạy audit.")
    out += ["", f"Bài học đã ghi: {len(rules.read(h.dir))} (xem `harness/lessons.md`, luật sinh ra ở `harness/rules.gen.md`)."]
    return "\n".join(out) + "\n"


def gate_md(h, phase_key):
    p = h.phase(phase_key)
    gate = next(t for t in h.tasks if t["phase"] == phase_key and t["gate"])
    rec = h.state["tasks"].get(gate["id"], {})
    out = [f"# Cổng {phase_key}: {p['name']}", "",
           f"Sinh bằng `harness/run.ps1 gate {phase_key}` lúc {time.strftime('%Y-%m-%d %H:%M')}. Số liệu lấy từ `harness/state.json` và log của harness.", "",
           f"**Trạng thái cổng: {machine.SHORT[h.status(gate['id'])]}.** \"Xanh tự động\" nghĩa là check tự động đạt; không có nghĩa là bạn đã nghiệm thu.", "",
           f"Mục tiêu của phase: {p['goal']}", "", f"Điều kiện qua cổng: {p['gate']}", "",
           "## 1. Tình trạng từng task", "", "| Task | Việc | Trạng thái | Commit | Nợ duyệt |", "|---|---|---|---|---|"]
    for t in sorted((t for t in h.tasks if t["phase"] == phase_key and not t["gate"]), key=lambda t: (t["group"], t["id"])):
        r = h.state["tasks"].get(t["id"], {})
        st = "hoãn" if t["defer"] and h.status(t["id"]) == "todo" else machine.SHORT[h.status(t["id"])]
        out.append(f"| {t['id']} | {t['name']} | {st}{' (trước harness)' if r.get('legacy') else ''} | {(r.get('commit') or '')[:8]} | {', '.join(r.get('debt') or []) or '-'} |")
    out += ["", "## 2. Tiêu chí của cổng", "", "| Tiêu chí | Cách kiểm |", "|---|---|"]
    for c in gate["criteria"]:
        out.append(f"| {c['text']} | {'; '.join(CHECK_LABEL[k['kind']](k) for k in c['checks'])} |")
    out += ["", "## 3. Cần bạn xem", ""]
    manual = [(t["id"], k) for t in h.tasks if t["phase"] == phase_key for c in t["criteria"] for k in c["checks"] if k["kind"] == "manual"]
    out += [f"- `{tid}` / `{k['key']}`" + (" (trên thiết bị)" if k.get("device") else "") + f": {k['note']}" for tid, k in manual] or ["Không có mục nào cần người."]
    if rec.get("last_check"):
        out += ["", "## 4. Lần chạy cổng gần nhất", "", f"{rec['last_check']['at']}: {rec['last_check']['overall']}. Log: `{rec['last_check']['dir']}`"]
    out += ["", "## 5. Cách duyệt", "",
            f"Sao mẫu ở log của lần post cổng (`approval-request.json`) thành `harness/approvals/{gate['id']}.json`, điền `reviewer` là `{project.get(h.cfg, 'reviewer')}`, `date`, và `note` cho từng mục bạn đồng ý, rồi tự `git commit`. Sau đó báo mình chạy lại `post {gate['id']}`."]
    return "\n".join(out) + "\n"


def write_gate(h, phase_key):
    return _w(os.path.join(h.dir, "gates", phase_key, "REPORT.md"), gate_md(h, phase_key))


def write_all(h):
    rules.gen(h.dir)
    return [_w(os.path.join(h.dir, "TASKS.md"), tasks_md(h)), _w(os.path.join(h.dir, "STATUS.md"), status_md(h))]


def prompt(h, t):
    with open(os.path.join(h.dir, "prompts", "task.md.tmpl"), encoding="utf8") as f:
        tmpl = f.read()
    with open(os.path.join(h.dir, "rules.gen.md"), encoding="utf8") as f:
        gen = "".join(l for l in f if l.startswith("- "))
    checks_txt = "\n".join(f"- {CHECK_LABEL[k['kind']](k)}" for c in t["criteria"] for k in c["checks"])
    always = "\n".join("- `" + p.format(id=t["id"]) + "`" for p in T.ALWAYS_ALLOWED + list(T.EXTRA_ALLOWED))
    fill = {"ID": t["id"], "TASK_BLOCK": task_block(t, h), "RULES_GEN": gen or "(chưa có)",
            "OWNS": ", ".join(f"`{p}`" for p in t["owns"]) or "không", "NEW": ", ".join(f"`{p}`" for p in t["new"] + [r + " (xoá hoặc chuyển đi)" for r in t.get("removes", [])]) or "không",
            "ALWAYS": always, "CHECKS": checks_txt or "(chưa có check)", "FORBIDDEN": ", ".join(f"`{p}`" for p in T.FORBIDDEN),
            "PROJECT": project.get(h.cfg, "project_name"), "ROOT": h.root, "BRANCH": project.get(h.cfg, "branch"),
            "REVIEWER": project.get(h.cfg, "reviewer"), "DEVICE": project.get(h.cfg, "device_name")}
    for k, v in fill.items():
        tmpl = tmpl.replace("{{" + k + "}}", v)
    return tmpl
