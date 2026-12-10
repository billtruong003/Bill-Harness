"""Human approval files in harness/approvals/<TASK>.json.

An approval counts only when tracked, unmodified since its last commit, authored by the
configured reviewer, and free of any AI co-author trailer.
"""
import json
import os
import re
import subprocess
from typing import Callable, Iterable

from config import DEFAULT_AI_TRAILERS

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
AI_TRAILER = DEFAULT_AI_TRAILERS[0]  # kept for direct caller compatibility


def path_for(harness_dir: str, task_id: str) -> str:
    return os.path.join(harness_dir, "approvals", task_id + ".json")


def _normalize_trailers(trailers: str | Iterable[str] | None) -> list[str]:
    if trailers is None:
        return list(DEFAULT_AI_TRAILERS)
    if isinstance(trailers, str):
        return [trailers] if trailers.strip() else []
    return [str(t).strip() for t in trailers if str(t).strip()]


def _provenance(
    root: str,
    rel: str,
    trailer: str | Iterable[str] | None = None,
    reviewer_email: str = "",
) -> tuple[bool, str]:
    """Checks that rel is committed, clean, and has no AI trailer in its latest commit."""
    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", root] + list(args),
            capture_output=True,
            text=True,
            encoding="utf8",
            errors="replace",
        )

    if git("ls-files", "--error-unmatch", rel).returncode != 0:
        return False, "chưa commit"
    if git("status", "--porcelain", "--", rel).stdout.strip():
        return False, "có thay đổi chưa commit"

    body = git("log", "-1", "--format=%B", "--", rel).stdout
    body_lower = body.lower()
    for marker in _normalize_trailers(trailer):
        if marker.lower() in body_lower:
            return False, "commit cuối có dòng Co-Authored-By của AI; người duyệt phải tự commit"

    if reviewer_email:
        author_email = git("log", "-1", "--format=%ae", "--", rel).stdout.strip().lower()
        if author_email != reviewer_email.strip().lower():
            return False, f"email commit ({author_email}) khác reviewer_email ({reviewer_email})"

    return True, ""


def load(
    root: str,
    harness_dir: str,
    task_id: str,
    provenance: Callable = _provenance,
    reviewer: str = "Owner",
    trailer: str | Iterable[str] | None = None,
    reviewer_email: str = "",
) -> tuple[dict[str, str], str]:
    """Returns (valid_items, reason). valid_items maps key -> note; reason is '' when valid."""
    full = path_for(harness_dir, task_id)
    if not os.path.isfile(full):
        return {}, "chưa có file duyệt"

    try:
        with open(full, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        return {}, f"file duyệt hỏng: {exc}"

    if data.get("reviewer") != reviewer:
        return {}, f'reviewer phải đúng chữ "{reviewer}"'
    if not DATE_RE.match(str(data.get("date", ""))):
        return {}, "date phải dạng YYYY-MM-DD"

    rel = os.path.relpath(full, root).replace("\\", "/")
    if provenance is _provenance:
        ok, reason = _provenance(root, rel, trailer=trailer, reviewer_email=reviewer_email)
    else:
        ok, reason = provenance(root, rel)
    if not ok:
        return {}, reason

    items: dict[str, str] = {}
    for key, entry in (data.get("items") or {}).items():
        note = (entry or {}).get("note", "") if isinstance(entry, dict) else ""
        if str(note).strip():
            items[key] = str(note).strip()
    return items, "" if items else "không mục nào có note"


def request_template(task_id: str, pending: list[tuple[str, str]], reviewer: str = "Owner") -> dict:
    """Template written to logs for the reviewer to fill in and commit."""
    return {
        "_huong_dan": (
            f"Điền reviewer là {reviewer}, date (YYYY-MM-DD), và note cho từng mục đồng ý; "
            f"xoá mục không đồng ý. Lưu thành harness/approvals/{task_id}.json rồi tự git add + git commit "
            "(hoặc dùng `run approve`)."
        ),
        "reviewer": "",
        "date": "",
        "items": {key: {"_can_kiem": note, "note": ""} for key, note in pending},
    }
