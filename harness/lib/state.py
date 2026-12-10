"""Persistent harness state with monotonic attempts ratchet."""
import json
import os
import time
from typing import Any


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def read_json(path: str, default: Any = None) -> Any:
    try:
        with open(path, encoding="utf8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path: str, data: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


class StateStore:
    """Manages harness/state.json with atomic writes and monotonic attempt counts."""

    def __init__(self, path: str):
        self.path = path
        self.data = self._load()

    def _load(self) -> dict[str, Any]:
        if not os.path.exists(self.path):
            return {"version": 2, "tasks": {}, "audits": []}
        with open(self.path, encoding="utf8") as f:
            return json.load(f)

    def save(self) -> None:
        if os.path.exists(self.path):
            with open(self.path, encoding="utf8") as f:
                old = json.load(f)
            for tid, prev in old.get("tasks", {}).items():
                curr = self.data["tasks"].get(tid)
                if curr and curr.get("attempts", 0) < prev.get("attempts", 0):
                    raise SystemExit(
                        f"từ chối lưu: attempts của {tid} giảm (dùng reopen để cho thêm lượt)"
                    )
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.replace(tmp, self.path)

    def rec(self, tid: str) -> dict[str, Any]:
        return self.data["tasks"].setdefault(
            tid,
            {"status": "todo", "attempts": 0, "extra_attempts": 0, "posts": 0, "history": []},
        )

    def status(self, tid: str) -> str:
        return self.data["tasks"].get(tid, {}).get("status", "todo")

    def note(self, tid: str, event: str, **extra: Any) -> None:
        self.rec(tid)["history"].append({"at": now(), "event": event, **extra})
