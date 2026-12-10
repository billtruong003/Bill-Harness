"""State machine of Bill Harness. Entry point: harness/lib/cli.py (or run.ps1 / run.sh)."""
import json
import os
import sys
import time
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import adapters as A       # noqa: E402
import approvals           # noqa: E402
import bootstrap           # noqa: E402
import checks              # noqa: E402
import config              # noqa: E402
import git_ops             # noqa: E402
from globs import norm, overlaps  # noqa: E402
import memory              # noqa: E402
from models import DONE_STATUSES, EXIT_MARKS, OPEN_STATUSES, STATUS_SHORT  # noqa: E402
from quarantine import QuarantineStore  # noqa: E402
import report              # noqa: E402
import rules               # noqa: E402
from state import StateStore, now, read_json, write_json  # noqa: E402
import tasks as T          # noqa: E402

DONE = DONE_STATUSES
OPEN = OPEN_STATUSES
SHORT = STATUS_SHORT


def _extract_pending(verdict: dict) -> list[tuple[str, str]]:
    """Extracts (manual_key, note) from pending rows using structured meta (no string slicing)."""
    out: list[tuple[str, str]] = []
    for row in verdict["rows"]:
        if row["exit"] != checks.PENDING:
            continue
        meta = row.get("meta") or {}
        key = meta.get("manual_key")
        if not key and row["id"].startswith("C-MANUAL[") and row["id"].endswith("]"):
            key = row["id"][9:-1]
        note = meta.get("note") or ((row.get("detail") or [""])[0])
        if key:
            out.append((key, note))
    return out


def _extract_failed_tests(verdict: dict) -> set[str]:
    """Reads failed test names from structured meta (fallback to legacy detail lines)."""
    out: set[str] = set()
    for row in (verdict or {}).get("rows", []):
        meta_failed = (row.get("meta") or {}).get("failed_tests")
        if meta_failed:
            out.update(meta_failed)
            continue
        for line in row.get("detail") or []:
            if line.startswith("không đạt: "):
                out.add(line[len("không đạt: ") :])
    return out


class Harness:
    def __init__(self, root=T.ROOT, harness=T.HARNESS, state_path=None, task_dir=None, sh=None):
        self.root = root
        self.dir = harness
        self.state_path = state_path or os.environ.get("HARNESS_STATE") or os.path.join(harness, "state.json")
        self.task_dir = task_dir or os.path.join(harness, "tasks")
        self.sh = sh
        self.batch = False
        self.cfg = config.load(harness)
        self.adapters = A.load_for_config(self.cfg)
        self.phases, self.ideas, self.tasks = T.load(self.task_dir)
        self.ids = T.by_id(self.tasks)
        self.store = StateStore(self.state_path)
        self.state = self.store.data

    # ------------------------------------------------------------ State helpers

    def save(self) -> None:
        self.store.save()

    def rec(self, tid: str) -> dict[str, Any]:
        return self.store.rec(tid)

    def status(self, tid: str) -> str:
        return self.store.status(tid)

    def note(self, tid: str, event: str, **extra: Any) -> None:
        self.store.note(tid, event, **extra)

    # ------------------------------------------------------------ Git & context helpers

    def git(self, *args: str) -> tuple[int, str]:
        return git_ops.run_git(self.root, *args)

    def head(self) -> str:
        return git_ops.head(self.root)

    def _state_ignore_patterns(self) -> list[str]:
        rel_state = norm(os.path.relpath(self.state_path, self.root))
        return ["harness/state.json", "harness/MORNING_BRIEF.md", "harness/memory/index.db*", rel_state]

    def dirty(self) -> list[str]:
        return git_ops.dirty_files(self.root, ignore_paths=self._state_ignore_patterns())

    def tree_sha(self) -> str:
        ignore = list(git_ops.TREE_IGNORE_DEFAULT) + self._state_ignore_patterns()
        return git_ops.tree_sha(self.root, ignore_paths=ignore)

    def ctx(self, logdir: str, fail_fast: bool = True, max_tier: str = "fast") -> checks.Ctx:
        extra_allowed = config.get(self.cfg, "always_allowed")
        c = checks.Ctx(self.root, self.dir, self.cfg, logdir, sh=self.sh)
        c.batch = bool(self.batch)
        c.fail_fast = fail_fast
        c.max_tier = max_tier
        c.audit_phase = lambda phase: self._audit_phase_for_gate(phase, c)
        c.finished_scopes = {
            t["id"]: T.allowed_paths(t, extra_allowed=extra_allowed)
            for t in self.tasks
            if self.status(t["id"]) in DONE or self.status(t["id"]) == "escalated"
        }
        c.known_red = self.known_red()
        return c

    def known_red(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for task in self.tasks:
            rec = self.state["tasks"].get(task["id"]) or {}
            if rec.get("status") != "escalated" or not rec.get("last_check"):
                continue
            verdict_path = os.path.join(self.root, rec["last_check"]["dir"], "verdict.json")
            verdict = read_json(verdict_path)
            own = {
                name
                for crit in task["criteria"]
                for chk in crit["checks"]
                if chk["kind"] in ("unity_test", "dotnet_test")
                for name in chk["names"]
            }
            for name in _extract_failed_tests(verdict):
                if name in own:
                    out[name] = task["id"]
        return out

    def require_sound(self) -> None:
        bad = T.problems(self.phases, self.ideas, self.tasks, self.root)
        if bad:
            print("Dữ liệu task có lỗi, sửa trước khi chạy:")
            for item in bad[:40]:
                print("  -", item)
            raise SystemExit(1)

    def task(self, tid: str) -> dict:
        if tid not in self.ids:
            raise SystemExit(f"không có task {tid}")
        return self.ids[tid]

    def phase(self, key: str) -> dict:
        p = T.phase_of(self.phases, key)
        if not p:
            raise SystemExit(f"không có phase {key}")
        return p

    def deps_done(self, task: dict) -> list[str]:
        return [d for d in T.effective_deps(self.tasks, task) if self.status(d) not in DONE]

    def phase_blockers(self, task: dict) -> list[str]:
        p = self.phase(task["phase"])
        out: list[str] = []
        if not p.get("armed"):
            out.append(f"phase {p['key']} chưa viết xong check (armed=False)")
        miss = T.missing(self.tasks, p["key"])
        if miss:
            out.append(f"phase {p['key']} còn {len(miss)} tiêu chí chưa có check")

        for prev in p.get("after", []):
            prev_phase = self.phase(prev)
            gate_blocks = bool(prev_phase.get("gate_blocks"))
            for other in self.tasks:
                if other["phase"] != prev or other["defer"]:
                    continue
                st = self.status(other["id"])
                if other["gate"]:
                    ok = st in DONE if gate_blocks else st in ("pending-human", "integrated", "not-applicable")
                    if not ok:
                        need = "được duyệt" if gate_blocks else "chạy"
                        out.append(f"cổng {other['id']} của phase trước chưa {need}")
                elif st not in DONE:
                    out.append(f"phase trước {prev} còn task chưa xong ({other['id']})")
                    break
        return out

    def file_clash(self, task: dict) -> str | None:
        mine = T.touched(task)
        for other in self.tasks:
            if other["id"] == task["id"] or self.status(other["id"]) not in ("running", "red"):
                continue
            hit = overlaps(mine, T.touched(other))
            if hit:
                return f"{other['id']} đang chạy và đụng file {hit[0][1]}"
        return None

    def ready(self, task: dict) -> tuple[bool, list[str]]:
        reasons: list[str] = []
        st = self.status(task["id"])
        if st != "todo":
            reasons.append(f"trạng thái {st}")
        if task["defer"]:
            reasons.append(f"hoãn: {task['defer']}")
        waiting = self.deps_done(task)
        if waiting:
            suffix = "…" if len(waiting) > 6 else ""
            reasons.append("chờ " + ", ".join(waiting[:6]) + suffix)
        reasons.extend(self.phase_blockers(task))
        clash = self.file_clash(task)
        if clash:
            reasons.append(clash)
        return not reasons, reasons

    def logdir(self, tid: str, kind: str = "post") -> str:
        rec = self.rec(tid)
        base = os.path.join(self.dir, "logs", tid)
        n = rec["posts"] + 1
        leaf = f"{n}" if kind == "post" else f"{kind}-{time.strftime('%Y%m%dT%H%M%S')}"
        path = os.path.join(base, leaf)
        suffix = 1
        while os.path.exists(path):
            suffix += 1
            path = os.path.join(base, f"{n}.{suffix}")
        return path

    # ------------------------------------------------------------ Commands

    def cmd_validate(self, a) -> int:
        bad = T.problems(self.phases, self.ideas, self.tasks, self.root)
        if getattr(a, "as_json", False):
            print(json.dumps({"ok": not bad, "tasks": len(self.tasks), "phases": len(self.phases), "problems": bad}, ensure_ascii=False))
            return 1 if bad else 0
        for item in bad:
            print("-", item)
        print(f"{len(self.tasks)} task, {len(self.phases)} phase, {len(self.ideas)} ý tưởng, {len(bad)} lỗi dữ liệu")
        return 1 if bad else 0

    def cmd_missing(self, a) -> int:
        miss = T.missing(self.tasks, a.scope)
        for tid, idx, text in miss:
            print(f"MISSING {tid} #{idx}: {text[:110]}")
        armed = [m for m in miss if self.phase(self.ids[m[0]]["phase"]).get("armed")]
        extra = f" ({len(armed)} thuộc phase đã armed)" if not a.scope else ""
        print(f"{len(miss)} tiêu chí chưa có check{extra}")
        return 1 if (miss if a.scope else armed) else 0

    def cmd_init(self, a) -> int:
        self.require_sound()
        for t in self.tasks:
            self.rec(t["id"])
        self.save()
        print(f"state có {len(self.state['tasks'])} task")
        return 0

    def cmd_sync(self, a) -> int:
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

    def cmd_status(self, a) -> int:
        if getattr(a, "as_json", False):
            payload = {
                "phases": [
                    {
                        "key": p["key"],
                        "name": p["name"],
                        "armed": bool(p.get("armed")),
                        "counts": report.phase_counts(self, p["key"]),
                    }
                    for p in self.phases
                    if not a.phase or p["key"] == a.phase
                ],
                "tasks": {
                    t["id"]: {
                        "phase": t["phase"],
                        "group": t["group"],
                        "size": t["size"],
                        "status": self.status(t["id"]),
                        "debt": self.state["tasks"].get(t["id"], {}).get("debt", []),
                    }
                    for t in self.tasks
                    if not a.phase or t["phase"] == a.phase
                },
            }
            print(json.dumps(payload, ensure_ascii=False))
            return 0
        print(render_status(self, a.phase))
        return 0

    def cmd_next(self, a) -> int:
        self.require_sound()
        running = [t["id"] for t in self.tasks if self.status(t["id"]) in ("running", "red")]
        ordered = sorted(self.tasks, key=lambda t: (self.phase(t["phase"])["order"], t["group"], t["id"]))
        candidates = []
        for t in ordered:
            if a.phase and t["phase"] != a.phase:
                continue
            ok, _ = self.ready(t)
            if ok:
                candidates.append(t)

        room = max(0, a.max - len(running))
        shown = candidates[:10] if a.dry else candidates[:room]
        if getattr(a, "as_json", False):
            print(
                json.dumps(
                    {
                        "running": running,
                        "room": room,
                        "ready": [{"id": t["id"], "phase": t["phase"], "group": t["group"], "size": t["size"], "name": t["name"], "gate": bool(t["gate"])} for t in shown],
                    },
                    ensure_ascii=False,
                )
            )
            return 0

        print(f"đang chạy: {', '.join(running) or 'không'}; còn {room} chỗ")
        for t in shown:
            print(f"  mở được: {t['id']}  [{t['phase']}/{t['group']}, {t['size']}]  {t['name']}")
        if not candidates:
            print("  không task nào mở được; xem 'status' để biết đang chờ gì")
        return 0

    def cmd_start(self, a) -> int:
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

    def cmd_post(self, a) -> int:
        self.require_sound()
        task = self.task(a.id)
        rec = self.rec(a.id)
        if rec["status"] not in OPEN:
            print(f"{a.id} đang ở trạng thái {rec['status']}; chỉ post task đang mở")
            return 1

        fail_fast = not getattr(a, "run_all", False)
        max_tier = getattr(a, "tier", None) or ("full" if task.get("gate") else "fast")
        use_cache = not a.dry and not getattr(a, "no_cache", False)
        cache_file = os.path.join(self.dir, "logs", a.id, "dry-cache.json")
        current_tree = self.tree_sha()

        logdir = self.logdir(a.id, "dry" if a.dry else "post")
        verdict = None
        if use_cache:
            cached = read_json(cache_file)
            if (
                isinstance(cached, dict)
                and cached.get("tree_sha") == current_tree
                and cached.get("max_tier") == max_tier
                and (cached.get("verdict") or {}).get("overall") in ("green", "pending-human")
            ):
                os.makedirs(logdir, exist_ok=True)
                verdict = dict(cached["verdict"])
                verdict["at"] = now()
                verdict["cached_from_dry"] = True

        if verdict is None:
            ctx = self.ctx(logdir, fail_fast=fail_fast, max_tier=max_tier)
            verdict = checks.run_task(ctx, task, base=rec["base"])
            verdict["tree_sha"] = current_tree

        write_json(os.path.join(logdir, "verdict.json"), verdict)

        pending = _extract_pending(verdict)
        if pending:
            reviewer = config.get(self.cfg, "reviewer")
            write_json(os.path.join(logdir, "approval-request.json"), approvals.request_template(a.id, pending, reviewer))

        if a.dry:
            if verdict["overall"] in ("green", "pending-human"):
                write_json(cache_file, {"tree_sha": current_tree, "max_tier": max_tier, "verdict": verdict})
            exit_code = {"green": 0, "red": 1, "pending-human": 3}[verdict["overall"]]
            if getattr(a, "as_json", False):
                print(json.dumps(verdict, ensure_ascii=False))
            else:
                print(render_verdict(task, verdict))
                print("log:", os.path.relpath(logdir, self.root))
            return exit_code

        rec["posts"] += 1
        rec["last_check"] = {
            "at": verdict["at"],
            "overall": verdict["overall"],
            "dir": norm(os.path.relpath(logdir, self.root)),
            "errors": verdict["errors"],
            "pending": [k for k, _ in pending],
            "tree_sha": verdict["tree_sha"],
        }
        rec["status"] = verdict["overall"]

        if verdict["overall"] == "red":
            if verdict["errors"]:
                if not getattr(a, "as_json", False):
                    print("Có check lỗi do harness hoặc môi trường (exit 2): sửa harness hay môi trường, không nới check.")
            else:
                rec["attempts"] += 1
            limit = config.get(self.cfg, "max_attempts") + rec["extra_attempts"]
            if rec["attempts"] >= limit:
                rec["status"] = "escalated"
                diag = os.path.join(self.dir, "logs", a.id, "DIAGNOSIS.md")
                with open(diag, "w", encoding="utf8") as f:
                    f.write(
                        f"# {a.id}: dừng sau {rec['attempts']} lượt đỏ\n\n"
                        f"Lần post cuối: {rec['last_check']['dir']}\n\n"
                        "Ghi nguyên nhân gốc ở đây rồi báo người duyệt. Thêm lượt chỉ qua `run reopen`.\n"
                    )
                if not getattr(a, "as_json", False):
                    print(f"{a.id} escalated: đã đỏ {rec['attempts']} lượt. Ghi chẩn đoán vào {os.path.relpath(diag, self.root)}")

        self.note(a.id, "post", overall=rec["status"])
        self.save()

        if getattr(a, "as_json", False):
            print(json.dumps({**verdict, "status": rec["status"], "attempts": rec["attempts"]}, ensure_ascii=False))
        else:
            print(render_verdict(task, verdict))
            if verdict.get("cached_from_dry"):
                print("(tái sử dụng kết quả post --dry vì cây file không đổi)")
            print("log:", os.path.relpath(logdir, self.root))
        return {"green": 0, "red": 1, "escalated": 1, "pending-human": 3}[rec["status"]]

    def cmd_integrate(self, a) -> int:
        task = self.task(a.id)
        rec = self.rec(a.id)
        if rec["status"] not in ("green", "pending-human"):
            print(f"{a.id} chưa xanh (đang {rec['status']}); post trước")
            return 1
        if task["gate"] and rec["status"] == "pending-human":
            print(f"{a.id} là cổng và còn chờ duyệt; người duyệt commit harness/approvals/{a.id}.json rồi post lại")
            return 1

        dirty = self.dirty()
        if dirty:
            print(f"còn {len(dirty)} file chưa commit (ví dụ {dirty[0]}); commit rồi mới tích hợp")
            return 1

        checked_tree = (rec.get("last_check") or {}).get("tree_sha")
        if checked_tree:
            current_tree = self.tree_sha()
            if current_tree != checked_tree:
                print(
                    f"từ chối tích hợp {a.id}: nội dung file đã thay đổi sau lần post xanh "
                    f"({checked_tree[:8]} != {current_tree[:8]}); chạy post lại"
                )
                return 1

        pending = list((rec.get("last_check") or {}).get("pending", []))
        rec.update(status="integrated", commit=self.head(), integrated_at=now(), debt=pending)
        self.note(a.id, "integrate", commit=rec["commit"])
        self.save()
        try:
            store = memory.MemoryStore(self.dir, self.cfg)
            result_md = os.path.join(self.dir, "results", f"{a.id}.md")
            store.record_task_summary(task, result_md, commit_sha=rec["commit"])
        except Exception:
            pass
        debt_txt = f", còn nợ duyệt: {', '.join(rec['debt'])}" if rec["debt"] else ""
        print(f"{a.id} đã tích hợp ở {rec['commit'][:8]}{debt_txt}")
        return 0

    def cmd_finish(self, a) -> int:
        """Pure-Python replacement for fin.sh: commit remaining task changes, integrate, commit state."""
        self.task(a.id)
        rec = self.rec(a.id)
        if rec["status"] not in ("green", "pending-human"):
            print(f"{a.id} chưa xanh (đang {rec['status']}); post trước khi finish")
            return 1

        checked_tree = (rec.get("last_check") or {}).get("tree_sha")
        if checked_tree and self.tree_sha() != checked_tree:
            print(f"từ chối finish {a.id}: nội dung file đã thay đổi sau lần post xanh; chạy post lại")
            return 1

        coauthor = getattr(a, "coauthor", "") or os.environ.get("HARNESS_COAUTHOR", "")
        if self.dirty():
            git_ops.commit_all(self.root, f"{a.id}: {a.message}", coauthor=coauthor)

        code = self.cmd_integrate(a)
        if code != 0:
            return code

        git_ops.commit_all(self.root, f"harness: state after {a.id}", coauthor=coauthor)
        return 0

    def cmd_adopt(self, a) -> int:
        self.require_sound()
        ids = [x.strip() for x in a.id.split(",") if x.strip()]
        for tid in ids:
            self.task(tid)
            if self.rec(tid)["status"] != "todo":
                print(f"{tid} đang {self.rec(tid)['status']}; adopt chỉ cho task chưa mở")
                return 1

        batch_dir = os.path.join(self.dir, "logs", "adopt", time.strftime("%Y%m%dT%H%M%S"))
        ctx = self.ctx(batch_dir)
        failed = 0
        for tid in ids:
            task = self.ids[tid]
            rec = self.rec(tid)
            verdict = checks.run_task(ctx, task, with_scope=False)
            write_json(os.path.join(batch_dir, tid + ".verdict.json"), verdict)
            print(render_verdict(task, verdict))
            if verdict["overall"] == "red":
                print(f"{tid} không adopt được: check đỏ")
                failed += 1
                continue
            pending = [k for k, _ in _extract_pending(verdict)]
            rec.update(
                status="integrated",
                commit=a.commit,
                integrated_at=now(),
                legacy=True,
                debt=pending,
                last_check={
                    "at": verdict["at"],
                    "overall": verdict["overall"],
                    "errors": [],
                    "pending": pending,
                    "dir": norm(os.path.relpath(batch_dir, self.root)),
                },
            )
            self.note(tid, "adopt", commit=a.commit, reason=a.reason)
            debt_txt = f", nợ duyệt: {', '.join(pending)}" if pending else ""
            print(f"{tid} adopt ở {a.commit[:8]}{debt_txt}")
        self.save()
        return 1 if failed else 0

    def cmd_mark(self, a) -> int:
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

    def cmd_reopen(self, a) -> int:
        self.task(a.id)
        rec = self.rec(a.id)
        if rec["status"] != "escalated" or not a.reason:
            print("reopen chỉ cho task escalated và cần --reason")
            return 1
        base_arg = getattr(a, "base", "")
        if base_arg:
            resolved = git_ops.resolve_commit(self.root, base_arg)
            if not resolved:
                print(f"--base {base_arg}: không có commit này")
                return 1
            rec["base"] = resolved
        rec["extra_attempts"] += 1
        rec["status"] = "running"
        self.note(a.id, "reopen", reason=a.reason, base=rec["base"])
        self.save()
        total_allowed = config.get(self.cfg, "max_attempts") + rec["extra_attempts"]
        print(f"{a.id}: thêm một lượt (tổng lượt cho phép {total_allowed})")
        return 0

    def _audit(self, ids: list[str], ctx: checks.Ctx) -> list[dict]:
        rows: list[dict] = []
        outer_started = ctx.started_at
        for tid in ids:
            task = self.ids[tid]
            base = self.rec(tid).get("base")
            ctx.started_at = git_ops.commit_timestamp(ctx.root, base, sh=ctx.sh) if base else None
            verdict = checks.run_task(ctx, task, with_scope=False)
            bad = [f"{r['id']}: {r['summary']}" for r in verdict["rows"] if r["exit"] in (checks.FAIL, checks.ERROR)]
            pending = [k for k, _ in _extract_pending(verdict)]
            rows.append({"task": tid, "overall": verdict["overall"], "bad": bad, "pending": pending})
        ctx.started_at = outer_started
        return rows

    def _audit_phase_for_gate(self, phase: str, ctx: checks.Ctx) -> tuple[int, str, list[str]]:
        ids = [t["id"] for t in self.tasks if t["phase"] == phase and not t["gate"] and self.status(t["id"]) == "integrated"]
        rows = self._audit(ids, ctx)
        red = [r for r in rows if r["overall"] == "red"]
        debts = [f"{r['task']}: {', '.join(r['pending'])}" for r in rows if r["pending"]]
        if red:
            detail = [f"{r['task']}: {'; '.join(r['bad'][:2])}" for r in red]
            return checks.FAIL, f"audit {phase}: {len(red)}/{len(rows)} task đỏ", detail
        suffix = f", {len(debts)} task còn nợ duyệt" if debts else ""
        return checks.PASS, f"audit {phase}: {len(rows)} task xanh{suffix}", debts

    def cmd_audit(self, a) -> int:
        self.require_sound()
        ids = [
            t["id"]
            for t in self.tasks
            if self.status(t["id"]) == "integrated" and not t["gate"] and (not a.phase or t["phase"] == a.phase)
        ]
        logdir = os.path.join(self.dir, "logs", "audit", time.strftime("%Y%m%dT%H%M%S"))
        rows = self._audit(ids, self.ctx(logdir, max_tier="group"))
        write_json(os.path.join(logdir, "audit.json"), rows)
        red = [r for r in rows if r["overall"] == "red"]
        for r in rows:
            self.rec(r["task"])["debt"] = r["pending"]
        self.state["audits"].append(
            {
                "at": now(),
                "phase": a.phase,
                "tasks": len(rows),
                "red": [r["task"] for r in red],
                "dir": norm(os.path.relpath(logdir, self.root)),
            }
        )
        self.save()
        if getattr(a, "as_json", False):
            print(json.dumps({"tasks": len(rows), "red": [r["task"] for r in red], "rows": rows}, ensure_ascii=False))
            return 1 if red else 0
        for r in red:
            print(f"HỒI QUY {r['task']}: {'; '.join(r['bad'][:3])}")
        debt_count = sum(1 for r in rows if r["pending"])
        print(f"audit: {len(rows)} task, {len(red)} hồi quy, {debt_count} task còn nợ duyệt")
        return 1 if red else 0

    def cmd_gate(self, a) -> int:
        path = report.write_gate(self, a.phase)
        print("đã ghi", os.path.relpath(path, self.root))
        return 0

    def cmd_report(self, a) -> int:
        self.require_sound()
        for p in report.write_all(self):
            print("đã ghi", os.path.relpath(p, self.root))
        return 0

    def cmd_prompt(self, a) -> int:
        print(report.prompt(self, self.task(a.id)))
        return 0

    def cmd_bootstrap(self, a) -> int:
        return bootstrap.run(self, a.stage)

    def cmd_lesson(self, a) -> int:
        action = a.lesson_cmd
        if action == "add":
            if a.kind not in rules.KINDS:
                print("lớp phải là một trong:", ", ".join(rules.KINDS))
                return 1
            code = rules.add(self.dir, a.task, a.check, a.kind, a.symptom, a.cause, a.fix)
            rules.gen(self.dir)
            print(code)
            return 0
        if action == "gen":
            print(rules.gen(self.dir), "rule")
            return 0
        rows = rules.read(self.dir)
        bad = rules.lint(rows)
        for item in bad:
            print("-", item)
        print(len(rows), "lesson,", len(bad), "lỗi")
        return 1 if bad else 0

    def cmd_mem(self, a) -> int:
        store = memory.MemoryStore(self.dir, self.cfg)
        sub = a.mem_cmd
        if sub == "search":
            hits = store.search(a.query, top=a.top, kind=a.kind)
            if getattr(a, "as_json", False):
                print(json.dumps(hits, ensure_ascii=False))
                return 0
            if not hits:
                print("không tìm thấy mục nhớ nào khớp")
                return 0
            for h in hits:
                print(f"- [{h['kind']}] ({h['score']}) {h['title']}: {h['body']}")
            return 0
        if sub == "add":
            files = [x.strip() for x in (a.files or "").split(",") if x.strip()]
            tags = [x.strip() for x in (a.tags or "").split(",") if x.strip()]
            row_id = store.add(
                a.kind,
                a.topic,
                a.title,
                a.body,
                files=files,
                tags=tags,
                task_id=a.task or "",
            )
            print(f"đã lưu memory #{row_id} ({a.kind}: {a.topic})")
            return 0
        if sub == "stats":
            st = store.stats()
            if getattr(a, "as_json", False):
                print(json.dumps(st, ensure_ascii=False))
            else:
                vec = "bật" if st["vector_enabled"] else "tắt (chỉ FTS5)"
                print(f"memory: {st['active_total']} active, {st['superseded']} superseded, vector={vec}, {st['by_kind']}")
            return 0
        if sub == "migrate-lessons":
            n = store.migrate_lessons()
            print(f"đã nhập {n} bài học từ lessons.md vào index.db")
            return 0
        if sub == "reindex":
            n = store.reindex()
            print(f"đã reindex memory ({n} vector cập nhật)")
            return 0
        return 1

    def cmd_quarantine(self, a) -> int:
        store = QuarantineStore(self.dir, threshold=int(self.cfg.get("flaky_threshold", 2)))
        if a.q_cmd == "list":
            entries = store.list_entries()
            if getattr(a, "as_json", False):
                print(json.dumps(entries, ensure_ascii=False))
                return 0
            if not entries:
                print("quarantine trống")
                return 0
            for e in entries:
                tag = "QUARANTINED" if e["quarantined"] else "watching"
                print(f"  [{tag:<11}] {e['test']} (flakes={e['flakes']}, last={e['last_seen']})")
            return 0
        if a.q_cmd == "clear":
            removed = store.clear(a.name)
            print(f"đã xoá {a.name} khỏi quarantine" if removed else f"không thấy {a.name} trong quarantine")
            return 0 if removed else 1
        return 1

    def cmd_preflight(self, a) -> int:
        """Checks plan soundness, environment readiness, and weak/bloated task specs before overnight autopilot."""
        problems = T.problems(self.phases, self.ideas, self.tasks, self.root)
        env_checks = bootstrap.env_items(self)
        env_bad = [f"{name} -> {fix}" for name, ok, fix in env_checks if not ok]
        warnings: list[str] = []

        for task in self.tasks:
            if a.phase and task["phase"] != a.phase:
                continue
            if task["gate"] or task["defer"] or self.status(task["id"]) in DONE:
                continue
            touched_count = len(T.touched(task))
            if task["size"] == "L" and touched_count > 8:
                warnings.append(f"{task['id']}: cỡ L đụng {touched_count} đường dẫn (nên chia nhỏ trước khi chạy đêm)")
            for crit in task["criteria"]:
                for chk in crit["checks"]:
                    if chk["kind"] == "cmd" and not chk.get("expect"):
                        warnings.append(f"{task['id']}: check cmd '{chk.get('name') or chk['run']}' thiếu expect (dễ xanh giả)")
            already = green_before(self, task)
            if already:
                warnings.append(f"{task['id']}: test đã có sẵn trước khi làm ({', '.join(already[:3])})")

        ok = not problems and not env_bad
        if getattr(a, "as_json", False):
            print(json.dumps({"ok": ok, "problems": problems, "env_errors": env_bad, "warnings": warnings}, ensure_ascii=False))
            return 0 if ok else 1

        if problems:
            print("LỖI DỮ LIỆU TASK:")
            for p in problems[:20]:
                print("  -", p)
        if env_bad:
            print("LỖI MÔI TRƯỜNG:")
            for e in env_bad:
                print("  -", e)
        if warnings:
            print(f"CẢNH BÁO CHẤT LƯỢNG PLAN ({len(warnings)}):")
            for w in warnings[:20]:
                print("  !", w)
        print(f"preflight: {'SẴN SÀNG' if ok else 'CHƯA ĐẠT'} ({len(problems)} lỗi task, {len(env_bad)} lỗi môi trường, {len(warnings)} cảnh báo)")
        return 0 if ok else 1

    def cmd_approve(self, a) -> int:
        """Creates/updates harness/approvals/<ID>.json as the human reviewer and commits cleanly (no AI trailer)."""
        task = self.task(a.id)
        reviewer_name = config.get(self.cfg, "reviewer")
        manual_checks = [
            (chk["key"], chk["note"])
            for crit in task["criteria"]
            for chk in crit["checks"]
            if chk["kind"] == "manual"
        ]
        if not manual_checks:
            print(f"{a.id} không có mục manual nào cần duyệt")
            return 1

        approval_path = approvals.path_for(self.dir, a.id)
        existing = read_json(approval_path) or {}
        items = dict(existing.get("items") or {})

        if a.key:
            valid_keys = {k for k, _ in manual_checks}
            if a.key not in valid_keys:
                print(f"{a.id} không có mục manual '{a.key}' (có: {', '.join(sorted(valid_keys))})")
                return 1
            if not (a.note or "").strip():
                print("cần --note khi duyệt bằng --key")
                return 1
            items[a.key] = {"note": a.note.strip()}
        else:
            for key, prompt_note in manual_checks:
                if key in items and (items[key] or {}).get("note"):
                    continue
                print(f"Mục `{key}`: {prompt_note}")
                ans = input("  Ghi chú duyệt (để trống = bỏ qua): ").strip()
                if ans:
                    items[key] = {"note": ans}

        if not items:
            print("chưa duyệt mục nào")
            return 1

        payload = {
            "reviewer": reviewer_name,
            "date": time.strftime("%Y-%m-%d"),
            "items": items,
        }
        write_json(approval_path, payload)
        rel = norm(os.path.relpath(approval_path, self.root))
        git_ops.run_git(self.root, "add", "--", rel)
        code, out = git_ops.run_git(self.root, "commit", "-q", "-m", f"approve {a.id}: {', '.join(sorted(items))}", "--", rel)
        if code != 0:
            print("không commit được file duyệt:", out[-200:])
            return 1
        print(f"đã duyệt & commit {rel} ({', '.join(sorted(items))})")
        return 0

    def cmd_autopilot(self, a) -> int:
        import autopilot

        rep = autopilot.run_autopilot(
            self,
            phase=a.phase,
            total_budget=a.budget,
            task_budget=a.task_budget,
            min_left=a.min_left,
            runner_name=a.runner,
            enable_review=not a.no_review,
            max_review_rounds=a.review_rounds,
            task_timeout=a.timeout,
            model_override=a.model or "",
            coauthor=a.coauthor or "",
        )
        print(f"[autopilot] {rep.stop_reason} | {len(rep.tasks)} task | ${rep.total_cost_usd:.2f} | xem harness/MORNING_BRIEF.md")
        escalated = [t for t in rep.tasks if t.status == "escalated"]
        return 1 if escalated else 0

    def _adapter_command(self, name: str, args) -> int:
        for adapter in self.adapters:
            handler = adapter.commands.get(name)
            if handler:
                return handler(self, args)
        print(f"lệnh '{name}' cần adapter tương ứng trong harness/config.json")
        return 2

    def cmd_baseline(self, a) -> int:
        return self._adapter_command("baseline", a)

    def cmd_server(self, a) -> int:
        return self._adapter_command("server", a)


# ---------------------------------------------------------------- Rendering & helpers

def green_before(harness: Harness, task: dict) -> list[str]:
    names = [
        name
        for crit in task["criteria"]
        for chk in crit["checks"]
        if chk["kind"] in ("unity_test", "dotnet_test")
        for name in chk["names"]
    ]
    if not names:
        return []
    found: set[str] = set()
    src = config.test_sources(harness.cfg)
    exts = tuple(src["ext"])
    for top in src["roots"]:
        for folder, _, files in os.walk(os.path.join(harness.root, top)):
            if any(part in folder for part in src["skip"]):
                continue
            for filename in files:
                if not filename.endswith(exts):
                    continue
                try:
                    with open(os.path.join(folder, filename), encoding="utf8", errors="replace") as f:
                        text = f.read()
                except OSError:
                    continue
                for name in names:
                    if name.split(".")[-1] + "(" in text:
                        found.add(name)
    return sorted(found)


def counts(harness: Harness, phase_key: str) -> dict[str, int]:
    return report.phase_counts(harness, phase_key)


def render_status(harness: Harness, phase: str | None = None) -> str:
    lines: list[str] = []
    for p in harness.phases:
        if phase and p["key"] != phase:
            continue
        c = report.phase_counts(harness, p["key"])
        total = sum(c.values())
        debt = sum(1 for t in harness.tasks if t["phase"] == p["key"] and harness.state["tasks"].get(t["id"], {}).get("debt"))
        parts = " ".join(f"{k} {v}" for k, v in sorted(c.items()) if k != "xong")
        debt_txt = f"  nợ duyệt {debt}" if debt else ""
        armed_txt = "" if p.get("armed") else "  [chưa armed]"
        lines.append(f"{p['key']:<4} {p['name']:<34} {c.get('xong', 0):>3}/{total:<3} {parts}{debt_txt}{armed_txt}")
        if phase:
            ordered = sorted((t for t in harness.tasks if t["phase"] == p["key"]), key=lambda t: (t["group"], t["id"]))
            for t in ordered:
                st = harness.status(t["id"])
                _, why = harness.ready(t) if st == "todo" else (True, [])
                lines.append(
                    f"   {t['id']:<12} nhóm {t['group']:<2} {t['size']} {SHORT[st]:<10} "
                    f"{t['name'][:48]:<48} {'; '.join(why)[:70]}"
                )
    return "\n".join(lines)


def render_verdict(task: dict, verdict: dict) -> str:
    lines = [f"{task['id']}: {verdict['overall'].upper()}"]
    for row in verdict["rows"]:
        where = f"#{row['criterion']}" if row["criterion"] else "chung"
        lines.append(f"  {EXIT_MARKS[row['exit']]} {where:<6} {row['id']:<44} {row['summary']}")
        for detail in row["detail"][:6]:
            lines.append(f"           - {detail}")
    return "\n".join(lines)


def main(argv=None) -> int:
    import cli
    return cli.main(argv)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8", errors="replace")
    sys.exit(main())
