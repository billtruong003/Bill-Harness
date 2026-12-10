"""Lights-Out Autopilot Orchestrator: runs planned tasks continuously without human presence.

Features:
- Fresh session per task with bounded Hybrid Memory bundle
- Auto-retry with compressed failure / Reviewer feedback (up to max_attempts)
- Adversarial Reviewer Agent on independent diff before integration
- Crash-safe rollback + skip-and-continue on escalated tasks (never dies early)
- Auto-audit after each completed parallel group
- Auto-pitfall extraction into Hybrid Memory when an attempt fails then recovers
- Realtime MORNING_BRIEF.md for 15-minute morning review
"""
from dataclasses import dataclass, field
import os
import time
from types import SimpleNamespace
from typing import Any, Callable

import config
import git_ops
import memory
from quarantine import QuarantineStore
import report
import reviewer
import runners
from state import now, read_json, write_json


@dataclass
class TaskRunSummary:
    task_id: str
    status: str  # integrated | pending-human | escalated | skipped
    attempts: int = 0
    review_rejects: int = 0
    cost_usd: float = 0.0
    minutes: float = 0.0
    commit: str = ""
    note: str = ""


@dataclass
class AutopilotReport:
    phase: str
    started_at: str
    stop_reason: str = ""
    total_cost_usd: float = 0.0
    tasks: list[TaskRunSummary] = field(default_factory=list)
    audits: list[dict[str, Any]] = field(default_factory=list)


def _summarize_verdict_failures(verdict: dict) -> str:
    lines: list[str] = []
    for row in verdict.get("rows", []):
        if row["exit"] in (1, 2):
            lines.append(f"- {row['id']}: {row['summary']}")
            for d in (row.get("detail") or [])[:12]:
                lines.append(f"    {d}")
    return "\n".join(lines[:35]) or "(xem verdict.json)"


def _write_scratchpad(harness_dir: str, task_id: str, lines: list[str]) -> str:
    path = os.path.join(harness_dir, "logs", task_id, "scratchpad.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf8") as f:
        f.write("\n".join(lines[-20:]) + "\n")
    return path


def _clear_scratchpad(harness_dir: str, task_id: str) -> None:
    path = os.path.join(harness_dir, "logs", task_id, "scratchpad.md")
    if os.path.exists(path):
        os.remove(path)


def _guard_forbidden_touched(root: str, base_rev: str) -> list[str]:
    _, committed = git_ops.run_git(root, "diff", "--name-only", base_rev, "HEAD", "--", "harness/approvals", "harness/thresholds.json", raw_stdout=True)
    _, working = git_ops.run_git(root, "status", "--porcelain", "--", "harness/approvals", "harness/thresholds.json", raw_stdout=True)
    touched = [line.strip() for line in (committed + "\n" + working).splitlines() if line.strip()]
    return touched


def write_morning_brief(harness, rep: AutopilotReport) -> str:
    """Generates harness/MORNING_BRIEF.md so the owner can review an overnight run in 15 minutes."""
    q_store = QuarantineStore(harness.dir)
    quarantined = [e for e in q_store.list_entries() if e.get("quarantined")]

    done = [t for t in rep.tasks if t.status in ("integrated", "pending-human")]
    escalated = [t for t in rep.tasks if t.status == "escalated"]
    review_catches = sum(t.review_rejects for t in rep.tasks)

    lines = [
        f"# Morning Brief — Phase {rep.phase or 'ALL'}",
        "",
        f"- **Bắt đầu:** {rep.started_at} | **Cập nhật:** {now()}",
        f"- **Trạng thái:** {rep.stop_reason or 'đang chạy'}",
        f"- **Kết quả:** **{len(done)}/{len(rep.tasks)}** task hoàn tất, **{len(escalated)}** task kẹt, "
        f"**{review_catches}** lỗi bị Reviewer chặn, tổng chi phí **${rep.total_cost_usd:.2f}**.",
        "",
        "## 1. Bảng tiến độ đêm qua",
        "",
        "| Task | Trạng thái | Lượt | Reviewer chặn | Chi phí | Phút | Commit | Ghi chú |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for t in rep.tasks:
        lines.append(
            f"| {t.task_id} | {t.status} | {t.attempts} | {t.review_rejects} | "
            f"${t.cost_usd:.2f} | {t.minutes:.1f} | {t.commit[:8] or '-'} | {t.note[:60]} |"
        )

    lines += ["", "## 2. Task kẹt cần bạn xử lý (`escalated`)", ""]
    if escalated:
        for t in escalated:
            lines.append(
                f"- **{t.task_id}**: {t.note} — xem `harness/logs/{t.task_id}/DIAGNOSIS.md` "
                f"và `harness/logs/{t.task_id}/failed.patch` (đã rollback sạch repo)."
            )
    else:
        lines.append("Không có.")

    debts = [
        (t["id"], t["name"], harness.state["tasks"].get(t["id"], {}).get("debt") or [])
        for t in harness.tasks
        if harness.state["tasks"].get(t["id"], {}).get("debt")
    ]
    lines += ["", "## 3. Mục cần bạn duyệt (`run approve <ID>`)", ""]
    if debts:
        for tid, name, keys in debts:
            lines.append(f"- **{tid}** ({name}): {', '.join(f'`{k}`' for k in keys)}")
    else:
        lines.append("Không có nợ duyệt.")

    lines += ["", "## 4. Audit nhóm & Flaky Quarantine", ""]
    if rep.audits:
        for a in rep.audits:
            red_txt = ", ".join(a["red"]) if a["red"] else "0 hồi quy"
            lines.append(f"- Group {a['group']}: {a['tasks']} task — {red_txt}")
    else:
        lines.append("- Chưa chạy group audit.")
    if quarantined:
        lines.append("- **Flaky đang bị quarantine:** " + ", ".join(f"`{q['test']}` ({q['flakes']}x)" for q in quarantined))

    out_path = os.path.join(harness.dir, "MORNING_BRIEF.md")
    with open(out_path, "w", encoding="utf8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return out_path


def _pick_next_task(harness, phase: str | None, skip_ids: set[str]) -> dict | None:
    ordered = sorted(harness.tasks, key=lambda t: (harness.phase(t["phase"])["order"], t["group"], t["id"]))
    for task in ordered:
        if phase and task["phase"] != phase:
            continue
        if task["gate"] or task["id"] in skip_ids:
            continue
        ok, _ = harness.ready(task)
        if ok:
            return task
    return None


def _group_finished(harness, phase_key: str, group_num: int) -> bool:
    for t in harness.tasks:
        if t["phase"] != phase_key or t["group"] != group_num or t["gate"] or t["defer"]:
            continue
        if harness.status(t["id"]) not in ("integrated", "not-applicable", "escalated"):
            return False
    return True


def _build_worker_prompt(harness, task: dict, attempt: int, feedback: str) -> str:
    base_prompt = report.prompt(harness, task)
    extra = [
        "",
        "## Chạy tự động xuyên đêm (autopilot)",
        "- Không có người trả lời câu hỏi. Gặp chỗ mơ hồ thì chọn giải pháp đơn giản nhất và ghi rõ vào mục Lệch.",
        "- Chỉ chạy `run post " + task["id"] + " --dry` (KHÔNG chạy cả bộ test nghìn test của toàn repo, KHÔNG tự gọi integrate/finish).",
        "- Đảm bảo test gọn đúng Test Contract, không viết test trùng lặp thừa thãi.",
        "- Không tự sửa `harness/approvals/`, `harness/thresholds.json`, `harness/lib/`.",
    ]
    if attempt > 1 and feedback:
        extra += [
            "",
            f"## Lỗi từ lượt trước (lượt {attempt - 1}) — SỬA ĐÚNG CÁC LỖI NÀY",
            feedback,
        ]
    return base_prompt + "\n".join(extra) + "\n"


def _load_spend_ledger(harness_dir: str) -> tuple[str, list[dict]]:
    path = os.path.join(harness_dir, "logs", "auto", "spend.json")
    data = read_json(path, [])
    return path, data if isinstance(data, list) else []


def run_autopilot(
    harness,
    *,
    phase: str | None = None,
    total_budget: float = 50.0,
    task_budget: float = 15.0,
    min_left: float = 2.0,
    runner_name: str = "claude",
    runner_fn: Callable[..., runners.RunOutcome] | None = None,
    reviewer_fn: Callable[..., runners.RunOutcome] | None = None,
    enable_review: bool = True,
    max_review_rounds: int = 2,
    task_timeout: int = 1800,
    model_override: str = "",
    coauthor: str = "",
    sleep_fn: Callable[[float], None] = time.sleep,
) -> AutopilotReport:
    """Runs ready non-gate tasks continuously until complete, blocked, or budget reached."""
    harness.require_sound()
    worker_runner = runner_fn or runners.RUNNERS.get(runner_name)
    if worker_runner is None:
        raise SystemExit(f"không có runner '{runner_name}' (chọn: {', '.join(runners.RUNNERS)})")
    rev_runner = reviewer_fn or worker_runner

    rep = AutopilotReport(phase=phase or "ALL", started_at=now())
    ledger_path, ledger = _load_spend_ledger(harness.dir)
    mem_store = memory.MemoryStore(harness.dir, harness.cfg)
    skip_ids: set[str] = set()
    audited_groups: set[tuple[str, int]] = set()

    if harness.dirty():
        rep.stop_reason = f"dừng ngay từ đầu: cây git chưa sạch ({harness.dirty()[0]})"
        write_morning_brief(harness, rep)
        return rep

    while True:
        remaining = total_budget - rep.total_cost_usd
        if remaining <= min_left:
            rep.stop_reason = f"dừng: ngân sách còn ${remaining:.2f} <= mức dự phòng ${min_left:.2f}"
            break

        task = _pick_next_task(harness, phase, skip_ids)
        if task is None:
            rep.stop_reason = "hoàn tất: không còn task thường mở được (còn cổng hoặc task chờ nhánh kẹt)"
            break

        tid = task["id"]
        t0 = time.time()
        summary = TaskRunSummary(task_id=tid, status="running")

        # Start task cleanly (do not pollute git with a separate 'start' commit)
        if harness.cmd_start(SimpleNamespace(id=tid)) != 0:
            skip_ids.add(tid)
            continue

        base_rev = harness.rec(tid)["base"]
        max_attempts = config.get(harness.cfg, "max_attempts") + harness.rec(tid).get("extra_attempts", 0)
        feedback = ""
        first_failure_note = ""
        review_rounds = 0
        task_cost = 0.0
        final_status = "escalated"
        final_note = ""

        while True:
            rec = harness.rec(tid)
            attempt_no = rec["attempts"] + 1
            summary.attempts = max(summary.attempts, attempt_no)

            if task_cost >= task_budget or (total_budget - rep.total_cost_usd - task_cost) <= 0.5:
                final_status = "escalated"
                final_note = f"hết trần chi phí task (${task_cost:.2f})"
                rec["status"] = "escalated"
                harness.save()
                break

            # 1. Build prompt & run Worker in a fresh session
            log_dir = os.path.join(harness.dir, "logs", tid)
            os.makedirs(log_dir, exist_ok=True)
            prompt_file = os.path.join(log_dir, f"auto-prompt-{attempt_no}-r{review_rounds}.md")
            stream_log = os.path.join(log_dir, f"auto-stream-{attempt_no}-r{review_rounds}.jsonl")
            with open(prompt_file, "w", encoding="utf8") as f:
                f.write(_build_worker_prompt(harness, task, attempt_no, feedback))

            model = runners.select_model(harness.cfg, role="worker", size=task["size"], attempt=attempt_no, override=model_override)
            budget_left = min(task_budget - task_cost, total_budget - rep.total_cost_usd - task_cost)

            outcome = runners.invoke_with_backoff(
                worker_runner,
                sleep_fn=sleep_fn,
                root=harness.root,
                prompt_file=prompt_file,
                model=model,
                budget=budget_left,
                timeout=task_timeout,
                stream_log=stream_log,
                cfg=harness.cfg,
                role="worker",
            )
            task_cost += outcome.cost_usd

            if outcome.timed_out or (not outcome.ok and outcome.error):
                # Crash / timeout recovery: clean working tree back to base before retrying
                git_ops.save_patch(harness.root, base_rev, os.path.join(log_dir, f"crash-attempt-{attempt_no}.patch"))
                git_ops.rollback_to(harness.root, base_rev)
                feedback = f"Worker gặp lỗi chạy ({outcome.error}); cây file đã rollback sạch, hãy làm lại gọn gàng."
                _write_scratchpad(harness.dir, tid, [f"attempt {attempt_no}: {outcome.error}"])
                rec["attempts"] += 1
                harness.note(tid, "autopilot-worker-error", error=outcome.error)
                if rec["attempts"] >= max_attempts:
                    rec["status"] = "escalated"
                    final_status = "escalated"
                    final_note = f"worker crash/timeout: {outcome.error}"
                    harness.save()
                    break
                harness.save()
                continue

            # 2. Hard guardrail: forbidden approvals/thresholds must never be touched
            forbidden_hit = _guard_forbidden_touched(harness.root, base_rev)
            if forbidden_hit:
                git_ops.rollback_to(harness.root, base_rev)
                rec["attempts"] = max_attempts
                rec["status"] = "escalated"
                final_status = "escalated"
                final_note = f"rào chắn: đụng file cấm ({', '.join(forbidden_hit[:3])})"
                harness.save()
                break

            # 3. Mechanical Gate: official post (reuses dry cache if unchanged)
            post_args = SimpleNamespace(
                id=tid,
                dry=False,
                run_all=False,
                no_cache=False,
                tier=None,
                batch=harness.batch,
                as_json=False,
            )
            post_code = harness.cmd_post(post_args)
            last_dir = (harness.rec(tid).get("last_check") or {}).get("dir", "")
            verdict = read_json(os.path.join(harness.root, last_dir, "verdict.json"), {}) if last_dir else {}
            status_now = harness.status(tid)

            if status_now == "escalated":
                final_status = "escalated"
                final_note = f"đỏ hết {harness.rec(tid)['attempts']} lượt"
                break

            if post_code == 1 or status_now == "red":
                # Environment/harness error (exit 2) did not consume attempt; avoid infinite loop
                if verdict.get("errors"):
                    final_status = "escalated"
                    final_note = f"lỗi môi trường: {', '.join(verdict['errors'][:3])}"
                    harness.rec(tid)["status"] = "escalated"
                    harness.save()
                    break
                feedback = _summarize_verdict_failures(verdict)
                if not first_failure_note:
                    first_failure_note = feedback.splitlines()[0] if feedback else "check đỏ lượt 1"
                _write_scratchpad(harness.dir, tid, [f"# Lượt {attempt_no} đỏ", feedback])
                continue

            # 4. Adversarial Reviewer Gate (only when mechanical checks are green / pending-human)
            if enable_review and review_rounds < max_review_rounds:
                review_rounds += 1
                rev_model = runners.select_model(harness.cfg, role="reviewer", size=task["size"], override=model_override)
                rev_budget = min(3.0, max(0.5, task_budget - task_cost))
                decision = reviewer.run_review(
                    root=harness.root,
                    harness_dir=harness.dir,
                    cfg=harness.cfg,
                    task=task,
                    base_rev=base_rev,
                    verdict=verdict,
                    runner_fn=rev_runner,
                    model=rev_model,
                    budget=rev_budget,
                    round_num=review_rounds,
                    sleep_fn=sleep_fn,
                )
                task_cost += decision.cost_usd
                if not decision.approved:
                    summary.review_rejects += 1
                    feedback = decision.format_feedback()
                    if not first_failure_note:
                        first_failure_note = f"Reviewer reject: {decision.summary}"
                    _write_scratchpad(harness.dir, tid, [f"# Reviewer vòng {review_rounds} reject", feedback])
                    if review_rounds >= max_review_rounds:
                        harness.rec(tid)["attempts"] += 1
                        if harness.rec(tid)["attempts"] >= max_attempts:
                            harness.rec(tid)["status"] = "escalated"
                            final_status = "escalated"
                            final_note = f"Reviewer từ chối sau {review_rounds} vòng: {decision.summary}"
                            harness.save()
                            break
                    harness.rec(tid)["status"] = "red"
                    harness.save()
                    continue

            # 5. Atomic Finish (commit task + tree_sha verified integrate + commit state)
            fin_code = harness.cmd_finish(SimpleNamespace(id=tid, message=task["name"], coauthor=coauthor))
            if fin_code != 0:
                feedback = "finish thất bại (có thể cây file thay đổi sau post); kiểm tra lại và chạy post --dry."
                harness.rec(tid)["status"] = "red"
                harness.rec(tid)["attempts"] += 1
                if harness.rec(tid)["attempts"] >= max_attempts:
                    harness.rec(tid)["status"] = "escalated"
                    final_status = "escalated"
                    final_note = "finish từ chối do cây file lệch post"
                    harness.save()
                    break
                harness.save()
                continue

            _clear_scratchpad(harness.dir, tid)
            final_status = "pending-human" if post_code == 3 else "integrated"
            summary.commit = harness.rec(tid).get("commit", "")
            final_note = "xanh + qua Reviewer" if enable_review else "xanh"

            # Auto-learn pitfall if task failed earlier then recovered
            if first_failure_note:
                try:
                    mem_store.add(
                        kind="pitfall",
                        topic=f"auto-pitfall:{tid}",
                        title=f"Bài học từ {tid} ({task['name'][:40]})",
                        body=f"Từng gặp: {first_failure_note[:160]}. Đã khắc phục và qua kiểm tra.",
                        files=list(task.get("owns", [])) + list(task.get("new", [])),
                        tags=[task["phase"], "auto-learned"],
                        task_id=tid,
                        commit_sha=summary.commit,
                    )
                except Exception:
                    pass
            break

        # Handle escalated task: save patch, write DIAGNOSIS, rollback cleanly, skip-and-continue!
        if final_status == "escalated":
            log_dir = os.path.join(harness.dir, "logs", tid)
            patch_path = os.path.join(log_dir, "failed.patch")
            git_ops.save_patch(harness.root, base_rev, patch_path)
            diag_path = os.path.join(log_dir, "DIAGNOSIS.md")
            if not os.path.exists(diag_path):
                with open(diag_path, "w", encoding="utf8") as f:
                    f.write(f"# {tid}: escalated\n\nLý do: {final_note}\nPatch: `{os.path.relpath(patch_path, harness.root)}`\n")
            git_ops.rollback_to(harness.root, base_rev)
            harness.save()
            git_ops.commit_all(harness.root, f"harness: escalate {tid}", coauthor=coauthor)
            try:
                mem_store.add(
                    kind="diagnosis",
                    topic=f"diag:{tid}",
                    title=f"{tid} kẹt (escalated)",
                    body=final_note[:200],
                    files=list(task.get("owns", [])) + list(task.get("new", [])),
                    tags=[task["phase"], "escalated"],
                    task_id=tid,
                )
            except Exception:
                pass
            skip_ids.add(tid)

        summary.status = final_status
        summary.cost_usd = round(task_cost, 4)
        summary.minutes = round((time.time() - t0) / 60.0, 2)
        summary.note = final_note
        rep.tasks.append(summary)
        rep.total_cost_usd = round(rep.total_cost_usd + task_cost, 4)

        ledger.append(
            {
                "id": tid,
                "at": now(),
                "status": final_status,
                "cost": summary.cost_usd,
                "minutes": summary.minutes,
                "attempts": summary.attempts,
                "review_rejects": summary.review_rejects,
            }
        )
        write_json(ledger_path, ledger)

        # Auto-audit after completing a group
        grp_key = (task["phase"], task["group"])
        if grp_key not in audited_groups and _group_finished(harness, task["phase"], task["group"]):
            audited_groups.add(grp_key)
            harness.cmd_audit(SimpleNamespace(phase=task["phase"], batch=harness.batch, as_json=False))
            last_audit = harness.state.get("audits", [])[-1] if harness.state.get("audits") else None
            if last_audit:
                rep.audits.append({"group": task["group"], "tasks": last_audit["tasks"], "red": last_audit["red"]})
            git_ops.commit_all(harness.root, f"harness: audit {task['phase']} group {task['group']}", coauthor=coauthor)

        write_morning_brief(harness, rep)

    write_morning_brief(harness, rep)
    return rep
