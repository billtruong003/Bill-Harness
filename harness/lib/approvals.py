"""Approvals are written and committed by the reviewer (config "reviewer") only. The harness reads them and never writes here.

harness/approvals/<TASK>.json:
  { "reviewer": "<config reviewer>", "date": "2026-11-18", "items": { "<key>": { "note": "vì sao đạt" } } }
An approval counts only when the file is committed and the last commit touching it has no AI co-author line.
"""
import json
import os
import re
import subprocess

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
AI_TRAILER = "noreply@anthropic.com"   # default; config "ai_trailer" overrides


def path_for(harness_dir, task_id):
    return os.path.join(harness_dir, "approvals", task_id + ".json")


def _provenance(root, rel, trailer=AI_TRAILER):
    """(ok, reason). The file must be tracked, unmodified, and last committed without an AI trailer."""
    def git(*args):
        return subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, encoding="utf8", errors="replace")
    if git("ls-files", "--error-unmatch", rel).returncode != 0:
        return False, "chưa commit"
    if git("status", "--porcelain", "--", rel).stdout.strip():
        return False, "có thay đổi chưa commit"
    body = git("log", "-1", "--format=%B", "--", rel).stdout
    if trailer and trailer in body:
        return False, "commit cuối có dòng Co-Authored-By của AI; người duyệt phải tự commit"
    return True, ""


def load(root, harness_dir, task_id, provenance=_provenance, reviewer="Owner", trailer=AI_TRAILER):
    """Returns (items, reason). items: {key: note} that are valid; reason: why nothing is valid, or ''."""
    full = path_for(harness_dir, task_id)
    if not os.path.isfile(full):
        return {}, "chưa có file duyệt"
    try:
        with open(full, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        return {}, f"file duyệt hỏng: {e}"
    if data.get("reviewer") != reviewer:
        return {}, f"reviewer phải đúng chữ \"{reviewer}\""
    if not DATE_RE.match(str(data.get("date", ""))):
        return {}, "date phải dạng YYYY-MM-DD"
    rel = os.path.relpath(full, root).replace("\\", "/")
    ok, reason = provenance(root, rel) if provenance is not _provenance else _provenance(root, rel, trailer)
    if not ok:
        return {}, reason
    items = {}
    for key, entry in (data.get("items") or {}).items():
        note = (entry or {}).get("note", "") if isinstance(entry, dict) else ""
        if str(note).strip():
            items[key] = str(note).strip()
    return items, "" if items else "không mục nào có note"


def request_template(task_id, pending, reviewer="Owner"):
    """What the reviewer fills in. pending: list of (key, note-from-task)."""
    return {
        "_huong_dan": f"Điền reviewer là {reviewer}, date, và note cho từng mục đồng ý; xoá mục không đồng ý. "
                      f"Lưu thành harness/approvals/{task_id}.json rồi tự git add + git commit (không nhờ agent).",
        "reviewer": "",
        "date": "",
        "items": {key: {"_can_kiem": note, "note": ""} for key, note in pending},
    }
