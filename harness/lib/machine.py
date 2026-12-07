"""State machine of the harness. Run through harness/run.ps1 (or: python harness/lib/machine.py <command>).

  validate | missing [--scope N2] | status [--phase N2] | next [--phase N2] [--max 1] [--dry]
  init | sync [--dry] [--force]
  start <ID> | post <ID> [--dry] | integrate <ID> | adopt <ID> --commit <sha> --reason "..."
  mark <ID> not-applicable --reason "..." | reopen <ID> --reason "..."
  audit [--phase N2] | gate <PHASE> | report | prompt <ID> | baseline
  server start|status|publish | bootstrap [--stage env|server|device]

State lives in harness/state.json (override with HARNESS_STATE, or the older GR_STATE, for dry experiments). A finished task is never
run again; attempts only go up."""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import approvals   # noqa: E402
import project     # noqa: E402
import checks      # noqa: E402
import tasks as T  # noqa: E402
from globs import overlaps  # noqa: E402

DONE = ("integrated", "not-applicable")
OPEN = ("running", "red", "green", "pending-human")


class Harness:
    def __init__(self, root=T.ROOT, harness=T.HARNESS, state_path=None, task_dir=None, sh=None):
        self.root, self.dir = root, harness
        self.state_path = state_path or os.environ.get("HARNESS_STATE") or os.environ.get("GR_STATE") or os.path.join(harness, "state.json")
        self.task_dir = task_dir or os.path.join(harness, "tasks")
        self.sh = sh
        with open(os.path.join(harness, "config.json"), encoding="utf8") as f:
            self.cfg = json.load(f)
        T.EXTRA_ALLOWED[:] = project.get(self.cfg, "always_allowed")
        self.phases, self.ideas, self.tasks = T.load(self.task_dir)
        self.ids = T.by_id(self.tasks)
        self.state = self._load()

    # ------------------------------------------------------------ state
    def _load(self):
        if not os.path.exists(self.state_path):
            return {"version": 1, "tasks": {}, "audits": []}
        with open(self.state_path, encoding="utf8") as f:
            return json.load(f)

    def save(self):
        if os.path.exists(self.state_path):
            with open(self.state_path, encoding="utf8") as f:
                old = json.load(f)
            for tid, rec in old.get("tasks", {}).items():
                new = self.state["tasks"].get(tid)
                if new and new.get("attempts", 0) < rec.get("attempts", 0):
                    raise SystemExit(f"từ chối lưu: attempts của {tid} giảm (dùng reopen để cho thêm lượt)")
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf8") as f:
            json.dump(self.state, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, self.state_path)

    def rec(self, tid):
        return self.state["tasks"].setdefault(tid, {"status": "todo", "attempts": 0, "extra_attempts": 0, "posts": 0, "history": []})

    def status(self, tid):
        return self.state["tasks"].get(tid, {}).get("status", "todo")

    def note(self, tid, event, **extra):
        self.rec(tid)["history"].append({"at": now(), "event": event, **extra})

    # ------------------------------------------------------------ helpers
    def git(self, *args):
        p = subprocess.run(["git", "-C", self.root, "-c", "core.quotepath=false"] + list(args),
                           capture_output=True, text=True, encoding="utf8", errors="replace")
        return p.returncode, p.stdout.rstrip()   # keep leading spaces: porcelain status starts with one

    def head(self):
        code, out = self.git("rev-parse", "HEAD")
        if code != 0:
            raise SystemExit("không đọc được HEAD của git")
        return out.strip()

    def dirty(self):
        """Uncommitted paths, ignoring the harness's own state file."""
        _, out = self.git("status", "--porcelain", "--untracked-files=all")
        paths = [l[3:].strip().strip('"') for l in out.splitlines() if len(l) > 3]
        return [p for p in paths if not p.endswith("harness/state.json")]

    def ctx(self, logdir):
        c = checks.Ctx(self.root, self.dir, self.cfg, logdir, sh=self.sh)
        c.batch = bool(getattr(self, "batch", False))
        c.audit_phase = lambda phase: self._audit_phase_for_gate(phase, c)
        # Finished tasks' scopes: their commits may land while another task is open (a fix in between).
        # An escalated task's work is committed too (it frees the slot and waits for the reviewer): its commits are its own.
        c.finished_scopes = {t["id"]: T.allowed_paths(t) for t in self.tasks if self.status(t["id"]) in DONE or self.status(t["id"]) == "escalated"}
        c.known_red = self.known_red()
        return c

    def known_red(self):
        """Tests an escalated task failed on its own checks at its last post: test name -> task id. They wait for
        the reviewer with that task and are not another task's regression (checks.names_verdict)."""
        out = {}
        for t in self.tasks:
            rec = self.state["tasks"].get(t["id"]) or {}
            if rec.get("status") != "escalated" or not rec.get("last_check"):
                continue
            verdict = read_json(os.path.join(self.root, rec["last_check"]["dir"], "verdict.json"), None)
            own = {n for c in t["criteria"] for chk in c["checks"] if chk["kind"] in ("unity_test", "dotnet_test") for n in chk["names"]}
            for row in (verdict or {}).get("rows", []):
                for line in row.get("detail") or []:
                    if line.startswith("không đạt: ") and line[len("không đạt: "):] in own:
                        out[line[len("không đạt: "):]] = t["id"]
        return out

    def require_sound(self):
        bad = T.problems(self.phases, self.ideas, self.tasks, self.root)
        if bad:
            print("Dữ liệu task có lỗi, sửa trước khi chạy:")
            for b in bad[:40]:
                print("  -", b)
            raise SystemExit(1)

    def task(self, tid):
        if tid not in self.ids:
            raise SystemExit(f"không có task {tid}")
        return self.ids[tid]

    def phase(self, key):
        p = T.phase_of(self.phases, key)
        if not p:
            raise SystemExit(f"không có phase {key}")
        return p

    def deps_done(self, task):
        return [d for d in T.effective_deps(self.tasks, task) if self.status(d) not in DONE]

    def phase_blockers(self, task):
        """Why this task's phase may not start yet."""
        p = self.phase(task["phase"])
        out = []
        if not p.get("armed"):
            out.append(f"phase {p['key']} chưa viết xong check (armed=False)")
        miss = T.missing(self.tasks, p["key"])
        if miss:
            out.append(f"phase {p['key']} còn {len(miss)} tiêu chí chưa có check")
        for prev in p.get("after", []):
            for t in self.tasks:
                if t["phase"] != prev or t["defer"]:
                    continue
                st = self.status(t["id"])
                if t["gate"]:
                    ok = st in ("pending-human", "integrated", "not-applicable") if not self.phase(prev).get("gate_blocks") else st in DONE
                    if not ok:
                        out.append(f"cổng {t['id']} của phase trước chưa {'được duyệt' if self.phase(prev).get('gate_blocks') else 'chạy'}")
                elif st not in DONE:
                    out.append(f"phase trước {prev} còn task chưa xong ({t['id']})")
                    break
        return out

    def file_clash(self, task):
        mine = T.touched(task)
        for t in self.tasks:
            if t["id"] != task["id"] and self.status(t["id"]) in ("running", "red"):
                hit = overlaps(mine, T.touched(t))
                if hit:
                    return f"{t['id']} đang chạy và đụng file {hit[0][1]}"
        return None

    def ready(self, task):
        """(ok, reasons) for starting a task now."""
        reasons = []
        st = self.status(task["id"])
        if st != "todo":
            reasons.append(f"trạng thái {st}")
        if task["defer"]:
            reasons.append(f"hoãn: {task['defer']}")
        waiting = self.deps_done(task)
        if waiting:
            reasons.append("chờ " + ", ".join(waiting[:6]) + ("…" if len(waiting) > 6 else ""))
        reasons += self.phase_blockers(task)
        clash = self.file_clash(task)
        if clash:
            reasons.append(clash)
        return not reasons, reasons

    def logdir(self, tid, kind="post"):
        rec = self.rec(tid)
        base = os.path.join(self.dir, "logs", tid)
        n = rec["posts"] + 1
        path = os.path.join(base, f"{n}" if kind == "post" else f"{kind}-{time.strftime('%Y%m%dT%H%M%S')}")
        k = 1
        while os.path.exists(path):   # a red run's logs are never overwritten
            k += 1
            path = os.path.join(base, f"{n}.{k}")
        return path

    # ------------------------------------------------------------ commands
    def cmd_validate(self, a):
        bad = T.problems(self.phases, self.ideas, self.tasks, self.root)
        for b in bad:
            print("-", b)
        print(f"{len(self.tasks)} task, {len(self.phases)} phase, {len(self.ideas)} ý tưởng, {len(bad)} lỗi dữ liệu")
        return 1 if bad else 0

    def cmd_missing(self, a):
        miss = T.missing(self.tasks, a.scope)
        for tid, i, text in miss:
            print(f"MISSING {tid} #{i}: {text[:110]}")
        armed = [m for m in miss if self.phase(self.ids[m[0]]["phase"]).get("armed")]
        print(f"{len(miss)} tiêu chí chưa có check" + (f" ({len(armed)} thuộc phase đã armed)" if not a.scope else ""))
        return 1 if (miss if a.scope else armed) else 0

    def cmd_init(self, a):
        self.require_sound()
        for t in self.tasks:
            self.rec(t["id"])
        self.save()
        print(f"state có {len(self.state['tasks'])} task")
        return 0

    def cmd_sync(self, a):
        self.require_sound()
        added = [t["id"] for t in self.tasks if t["id"] not in self.state["tasks"]]
        dropped = [tid for tid, r in self.state["tasks"].items() if tid not in self.ids and r["status"] != "not-applicable"]
        orphans = [t["id"] for t in self.tasks for d in t["deps"] if d in dropped]
        print(f"thêm {len(added)}: {', '.join(added[:12])}")
        print(f"bỏ {len(dropped)}: {', '.join(dropped[:12])}")
        if (len(dropped) > 8 or orphans) and not a.force:
            print("từ chối: bỏ quá 8 task hoặc còn task phụ thuộc task bị bỏ; cần --force (người duyệt xác nhận)")
            return 1
        if a.dry:
            return 0
        for tid in added:
            self.rec(tid)
        for tid in dropped:
            self.state["tasks"][tid]["status"] = "not-applicable"
            self.note(tid, "dropped-by-sync")
        self.save()
        return 0

    def cmd_status(self, a):
        print(render_status(self, a.phase))
        return 0

    def cmd_next(self, a):
        self.require_sound()
        running = [t["id"] for t in self.tasks if self.status(t["id"]) in ("running", "red")]
        out = []
        for t in sorted(self.tasks, key=lambda t: (self.phase(t["phase"])["order"], t["group"], t["id"])):
            if a.phase and t["phase"] != a.phase:
                continue
            ok, _ = self.ready(t)
            if ok:
                out.append(t)
        room = max(0, a.max - len(running))
        print(f"đang chạy: {', '.join(running) or 'không'}; còn {room} chỗ")
        for t in out[:room] if not a.dry else out[:10]:
            print(f"  mở được: {t['id']}  [{t['phase']}/{t['group']}, {t['size']}]  {t['name']}")
        if not out:
            print("  không task nào mở được; xem 'status' để biết đang chờ gì")
        return 0

    def cmd_start(self, a):
        self.require_sound()
        task = self.task(a.id)
        ok, reasons = self.ready(task)
        if not ok:
            print(f"không mở được {a.id}: " + "; ".join(reasons))
            return 1
        dirty = self.dirty()
        if dirty:
            print(f"cây git chưa sạch ({len(dirty)} file, ví dụ {dirty[0]}); commit việc trước rồi mới mở task")
            return 1
        rec = self.rec(a.id)
        rec.update(status="running", base=self.head(), started_at=now())
        rec["green_before"] = green_before(self, task)
        self.note(a.id, "start", base=rec["base"])
        self.save()
        print(f"{a.id} đang chạy từ {rec['base'][:8]}")
        for line in rec["green_before"]:
            print("  cảnh báo, check có thể xanh ngay từ đầu (không có răng):", line)
        return 0

    def cmd_post(self, a):
        self.require_sound()
        task = self.task(a.id)
        rec = self.rec(a.id)
        if rec["status"] not in OPEN:
            print(f"{a.id} đang ở trạng thái {rec['status']}; chỉ post task đang mở")
            return 1
        logdir = self.logdir(a.id, "post" if not a.dry else "dry")
        verdict = checks.run_task(self.ctx(logdir), task, base=rec["base"])
        write_json(os.path.join(logdir, "verdict.json"), verdict)
        pending = [(r["id"][9:-1], (r["detail"] or [""])[0]) for r in verdict["rows"] if r["exit"] == checks.PENDING]
        if pending:
            write_json(os.path.join(logdir, "approval-request.json"), approvals.request_template(a.id, pending, project.get(self.cfg, "reviewer")))
        print(render_verdict(task, verdict))
        print("log:", os.path.relpath(logdir, self.root))
        if a.dry:
            return {"green": 0, "red": 1, "pending-human": 3}[verdict["overall"]]
        rec["posts"] += 1
        rec["last_check"] = {"at": verdict["at"], "overall": verdict["overall"], "dir": os.path.relpath(logdir, self.root).replace("\\", "/"),
                             "errors": verdict["errors"], "pending": [k for k, _ in pending]}
        rec["status"] = verdict["overall"]
        if verdict["overall"] == "red":
            if verdict["errors"]:
                print("Có check lỗi do harness hoặc môi trường (exit 2): sửa harness hay môi trường, không nới check.")
            else:
                rec["attempts"] += 1
            if rec["attempts"] >= project.get(self.cfg, "max_attempts") + rec["extra_attempts"]:
                rec["status"] = "escalated"
                diag = os.path.join(self.dir, "logs", a.id, "DIAGNOSIS.md")
                with open(diag, "w", encoding="utf8") as f:
                    f.write(f"# {a.id}: dừng sau {rec['attempts']} lượt đỏ\n\nLần post cuối: {rec['last_check']['dir']}\n\n"
                            "Ghi nguyên nhân gốc ở đây rồi báo người duyệt. Thêm lượt chỉ qua `run.ps1 reopen`.\n")
                print(f"{a.id} escalated: đã đỏ {rec['attempts']} lượt. Ghi chẩn đoán vào {os.path.relpath(diag, self.root)}")
        self.note(a.id, "post", overall=rec["status"])
        self.save()
        return {"green": 0, "red": 1, "escalated": 1, "pending-human": 3}[rec["status"]]

    def cmd_integrate(self, a):
        task = self.task(a.id)
        rec = self.rec(a.id)
        if rec["status"] not in ("green", "pending-human"):
            print(f"{a.id} chưa xanh (đang {rec['status']}); post trước")
            return 1
        if task["gate"] and rec["status"] == "pending-human":
            # A gate is the reviewer's acceptance of the phase: it stays open until approved, then is posted again.
            print(f"{a.id} là cổng và còn chờ duyệt; người duyệt commit harness/approvals/{a.id}.json rồi post lại")
            return 1
        dirty = self.dirty()
        if dirty:
            print(f"còn {len(dirty)} file chưa commit (ví dụ {dirty[0]}); commit rồi mới tích hợp")
            return 1
        rec.update(status="integrated", commit=self.head(), integrated_at=now(), debt=list(rec["last_check"].get("pending", [])))
        self.note(a.id, "integrate", commit=rec["commit"])
        self.save()
        debt = f", còn nợ duyệt: {', '.join(rec['debt'])}" if rec["debt"] else ""
        print(f"{a.id} đã tích hợp ở {rec['commit'][:8]}{debt}")
        return 0

    def cmd_adopt(self, a):
        """Work finished before the harness existed: its checks must still pass; scope and result are waived.
        Several IDs (comma separated) share one run of the expensive checks."""
        self.require_sound()
        ids = [x.strip() for x in a.id.split(",") if x.strip()]
        for tid in ids:
            self.task(tid)
            if self.rec(tid)["status"] != "todo":
                print(f"{tid} đang {self.rec(tid)['status']}; adopt chỉ cho task chưa mở")
                return 1
        batch = os.path.join(self.dir, "logs", "adopt", time.strftime("%Y%m%dT%H%M%S"))
        ctx = self.ctx(batch)
        failed = 0
        for tid in ids:
            task, rec = self.ids[tid], self.rec(tid)
            verdict = checks.run_task(ctx, task, with_scope=False)
            write_json(os.path.join(batch, tid + ".verdict.json"), verdict)
            print(render_verdict(task, verdict))
            if verdict["overall"] == "red":
                print(f"{tid} không adopt được: check đỏ")
                failed += 1
                continue
            pending = [r["id"][9:-1] for r in verdict["rows"] if r["exit"] == checks.PENDING]
            rec.update(status="integrated", commit=a.commit, integrated_at=now(), legacy=True, debt=pending,
                       last_check={"at": verdict["at"], "overall": verdict["overall"], "errors": [], "pending": pending,
                                   "dir": os.path.relpath(batch, self.root).replace(chr(92), "/")})
            self.note(tid, "adopt", commit=a.commit, reason=a.reason)
            print(f"{tid} adopt ở {a.commit[:8]}" + (f", nợ duyệt: {', '.join(pending)}" if pending else ""))
        self.save()
        return 1 if failed else 0

    def cmd_mark(self, a):
        self.task(a.id)
        if a.status != "not-applicable":
            print("mark chỉ nhận not-applicable")
            return 1
        if not a.reason:
            print("cần --reason")
            return 1
        self.rec(a.id)["status"] = "not-applicable"
        self.note(a.id, "mark", status=a.status, reason=a.reason)
        self.save()
        print(f"{a.id}: not-applicable ({a.reason})")
        return 0

    def cmd_reopen(self, a):
        rec = self.rec(a.id)
        if rec["status"] != "escalated" or not a.reason:
            print("reopen chỉ cho task escalated và cần --reason")
            return 1
        # A task reopened long after its escalation keeps its old base, so C-SCOPE charges it with other tasks' commits
        # made since then. --base moves the start point (usually HEAD); the escalated work is already committed.
        if getattr(a, "base", ""):
            code, out = self.git("rev-parse", "--verify", a.base + "^{commit}")
            if code != 0:
                print(f"--base {a.base}: không có commit này")
                return 1
            rec["base"] = out.strip()
        rec["extra_attempts"] += 1
        rec["status"] = "running"
        self.note(a.id, "reopen", reason=a.reason, base=rec["base"])
        self.save()
        print(f"{a.id}: thêm một lượt (tổng lượt cho phép {project.get(self.cfg, 'max_attempts') + rec['extra_attempts']})")
        return 0

    def _audit(self, ids, ctx):
        rows = []
        outer = getattr(ctx, "started_at", None)
        for tid in ids:
            task = self.ids[tid]
            # A clip is fresh against the audited task's own start, not the running task's (the gate's).
            base = self.rec(tid).get("base")
            code, out = ctx.sh(["git", "show", "-s", "--format=%ct", base], cwd=ctx.root) if base else (1, "")
            ctx.started_at = float(out.strip()) if code == 0 and out.strip().isdigit() else None
            verdict = checks.run_task(ctx, task, with_scope=False)
            # The gate's own audit criterion would recurse; it is judged by the caller.
            rows.append({"task": tid, "overall": verdict["overall"],
                         "bad": [r["id"] + ": " + r["summary"] for r in verdict["rows"] if r["exit"] in (checks.FAIL, checks.ERROR)],
                         "pending": [r["id"][9:-1] for r in verdict["rows"] if r["exit"] == checks.PENDING]})
        ctx.started_at = outer
        return rows

    def _audit_phase_for_gate(self, phase, ctx):
        ids = [t["id"] for t in self.tasks if t["phase"] == phase and not t["gate"] and self.status(t["id"]) == "integrated"]
        rows = self._audit(ids, ctx)
        red = [r for r in rows if r["overall"] == "red"]
        debts = [f"{r['task']}: {', '.join(r['pending'])}" for r in rows if r["pending"]]
        if red:
            return checks.FAIL, f"audit {phase}: {len(red)}/{len(rows)} task đỏ", [f"{r['task']}: {'; '.join(r['bad'][:2])}" for r in red]
        return checks.PASS, f"audit {phase}: {len(rows)} task xanh" + (f", {len(debts)} task còn nợ duyệt" if debts else ""), debts

    def cmd_audit(self, a):
        self.require_sound()
        ids = [t["id"] for t in self.tasks if self.status(t["id"]) == "integrated" and not t["gate"] and (not a.phase or t["phase"] == a.phase)]
        logdir = os.path.join(self.dir, "logs", "audit", time.strftime("%Y%m%dT%H%M%S"))
        rows = self._audit(ids, self.ctx(logdir))
        write_json(os.path.join(logdir, "audit.json"), rows)
        red = [r for r in rows if r["overall"] == "red"]
        for r in rows:
            rec = self.rec(r["task"])
            rec["debt"] = r["pending"]
        self.state["audits"].append({"at": now(), "phase": a.phase, "tasks": len(rows), "red": [r["task"] for r in red],
                                     "dir": os.path.relpath(logdir, self.root).replace("\\", "/")})
        self.save()
        for r in red:
            print(f"HỒI QUY {r['task']}: {'; '.join(r['bad'][:3])}")
        print(f"audit: {len(rows)} task, {len(red)} hồi quy, {sum(1 for r in rows if r['pending'])} task còn nợ duyệt")
        return 1 if red else 0

    def cmd_gate(self, a):
        import report
        path = report.write_gate(self, a.phase)
        print("đã ghi", os.path.relpath(path, self.root))
        return 0

    def cmd_report(self, a):
        import report
        self.require_sound()
        for p in report.write_all(self):
            print("đã ghi", os.path.relpath(p, self.root))
        return 0

    def cmd_prompt(self, a):
        import report
        print(report.prompt(self, self.task(a.id)))
        return 0

    def cmd_baseline(self, a):
        """Records the tests of the regression suite. Coordinator only, with every test passing."""
        reg = self.cfg["regression"]
        ctx = self.ctx(os.path.join(self.dir, "logs", "baseline", time.strftime("%Y%m%dT%H%M%S")))
        run = checks.unity_run_tests(ctx, reg["platform"], reg["assembly"], reg.get("category"))
        bad = [k for k, v in run["cases"].items() if v != "Passed"]
        if run["compile_errors"] or bad or not run["cases"]:
            print("không ghi baseline: bộ test chưa sạch", (run["compile_errors"] or bad)[:5])
            return 1
        write_json(os.path.join(self.dir, "baseline", "suite.json"), {"at": now(), "commit": self.head(), "tests": sorted(run["cases"])})
        print(f"baseline: {len(run['cases'])} test")
        return 0

    def cmd_server(self, a):
        import bootstrap
        return bootstrap.server(self, a.action)

    def cmd_bootstrap(self, a):
        import bootstrap
        return bootstrap.run(self, a.stage)


# ---------------------------------------------------------------- rendering and small helpers

def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def read_json(path, default=None):
    try:
        with open(path, encoding="utf8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def green_before(h, task):
    """Cheap test of whether a check could pass before any work: named tests that already exist in source."""
    names = [n for c in task["criteria"] for chk in c["checks"] if chk["kind"] in ("unity_test", "dotnet_test") for n in chk["names"]]
    if not names:
        return []
    found = set()
    src = project.test_sources(h.cfg)
    for top in src["roots"]:
        for folder, _, files in os.walk(os.path.join(h.root, top)):
            if any(part in folder for part in src["skip"]):
                continue
            for name in files:
                if name.endswith(tuple(src["ext"])):
                    try:
                        with open(os.path.join(folder, name), encoding="utf8", errors="replace") as f:
                            text = f.read()
                    except OSError:
                        continue
                    for n in names:
                        if n.split(".")[-1] + "(" in text:
                            found.add(n)
    return sorted(found)


SHORT = {"todo": "chưa", "running": "đang", "red": "đỏ", "green": "xanh", "pending-human": "chờ người",
         "integrated": "xong", "escalated": "kẹt", "not-applicable": "bỏ"}


def counts(h, phase_key):
    c = {}
    for t in h.tasks:
        if t["phase"] != phase_key:
            continue
        st = "hoãn" if t["defer"] and h.status(t["id"]) == "todo" else SHORT[h.status(t["id"])]
        c[st] = c.get(st, 0) + 1
    return c


def render_status(h, phase=None):
    lines = []
    for p in h.phases:
        if phase and p["key"] != phase:
            continue
        c = counts(h, p["key"])
        total = sum(c.values())
        debt = sum(1 for t in h.tasks if t["phase"] == p["key"] and h.state["tasks"].get(t["id"], {}).get("debt"))
        lines.append(f"{p['key']:<4} {p['name']:<34} {c.get('xong', 0):>3}/{total:<3} "
                     + " ".join(f"{k} {v}" for k, v in sorted(c.items()) if k != "xong")
                     + (f"  nợ duyệt {debt}" if debt else "") + ("" if p.get("armed") else "  [chưa armed]"))
        if phase:
            for t in sorted((t for t in h.tasks if t["phase"] == p["key"]), key=lambda t: (t["group"], t["id"])):
                st = h.status(t["id"])
                _, why = h.ready(t) if st == "todo" else (True, [])
                lines.append(f"   {t['id']:<12} nhóm {t['group']:<2} {t['size']} {SHORT[st]:<10} {t['name'][:48]:<48} {'; '.join(why)[:70]}")
    return "\n".join(lines)


def render_verdict(task, verdict):
    mark = {0: "ĐẠT ", 1: "ĐỎ  ", 2: "LỖI ", 3: "CHỜ "}
    lines = [f"{task['id']}: {verdict['overall'].upper()}"]
    for r in verdict["rows"]:
        where = f"#{r['criterion']}" if r["criterion"] else "chung"
        lines.append(f"  {mark[r['exit']]} {where:<6} {r['id']:<44} {r['summary']}")
        for d in r["detail"][:6]:
            lines.append(f"           - {d}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="run")
    sub = ap.add_subparsers(dest="command", required=True)

    def cmd(name, *args):
        sp = sub.add_parser(name)
        for flags, kw in args:
            sp.add_argument(*flags, **kw)
        return sp
    ID = (("id",), {})
    cmd("validate"); cmd("init"); cmd("report"); cmd("baseline")
    cmd("missing", (("--scope",), {"default": None}))
    cmd("status", (("--phase",), {"default": None}))
    cmd("next", (("--phase",), {"default": None}), (("--max",), {"type": int, "default": 1}), (("--dry",), {"action": "store_true"}))
    cmd("sync", (("--dry",), {"action": "store_true"}), (("--force",), {"action": "store_true"}))
    cmd("start", ID); cmd("integrate", ID); cmd("prompt", ID)
    BATCH = (("--batch",), {"action": "store_true", "help": "start Unity for every run instead of using the open Editor"})
    cmd("post", ID, (("--dry",), {"action": "store_true"}), BATCH)
    cmd("adopt", ID, (("--commit",), {"required": True}), (("--reason",), {"required": True}))
    cmd("mark", ID, (("status",), {}), (("--reason",), {"default": ""}))
    cmd("reopen", ID, (("--reason",), {"default": ""}), (("--base",), {"default": ""}))
    cmd("audit", (("--phase",), {"default": None}), BATCH)
    cmd("gate", (("phase",), {}))
    cmd("server", (("action",), {"choices": ["start", "status", "publish"]}))
    cmd("bootstrap", (("--stage",), {"default": "env", "choices": ["env", "server", "device"]}))
    a = ap.parse_args(argv)
    h = Harness()
    h.batch = bool(getattr(a, "batch", False))
    return getattr(h, "cmd_" + a.command)(a)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8", errors="replace")
    sys.exit(main())
