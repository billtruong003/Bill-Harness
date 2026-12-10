"""Unified flaky test quarantine store (harness/quarantine.json)."""
import os
from typing import Any

from state import now, read_json, write_json


class QuarantineStore:
    """Tracks flaky test occurrences and auto-quarantines repeat offenders."""

    def __init__(self, harness_dir: str, threshold: int = 2):
        self.path = os.path.join(harness_dir, "quarantine.json")
        self.threshold = max(1, int(threshold))
        self.data = self._load()

    def _load(self) -> dict[str, Any]:
        loaded = read_json(self.path)
        if isinstance(loaded, dict) and isinstance(loaded.get("tests"), dict):
            return loaded
        return {"version": 1, "tests": {}}

    def save(self) -> None:
        write_json(self.path, self.data)

    def record_flake(self, test_name: str, task_id: str = "", error: str = "") -> bool:
        """Increments flake count and auto-quarantines at threshold. Returns True if quarantined."""
        entry = self.data["tests"].setdefault(
            test_name,
            {"flakes": 0, "quarantined": False, "last_seen": "", "last_error": "", "task": ""},
        )
        entry["flakes"] = int(entry.get("flakes", 0)) + 1
        entry["last_seen"] = now()
        entry["last_error"] = (error or "")[:240]
        if task_id:
            entry["task"] = task_id
        if entry["flakes"] >= self.threshold:
            entry["quarantined"] = True
        self.save()
        return bool(entry["quarantined"])

    def is_quarantined(self, test_name: str) -> bool:
        entry = self.data["tests"].get(test_name)
        return bool(entry and entry.get("quarantined"))

    def quarantined_names(self) -> set[str]:
        return {name for name, entry in self.data["tests"].items() if entry.get("quarantined")}

    def clear(self, test_name: str) -> bool:
        if test_name in self.data["tests"]:
            del self.data["tests"][test_name]
            self.save()
            return True
        return False

    def list_entries(self) -> list[dict[str, Any]]:
        return [{"test": name, **entry} for name, entry in sorted(self.data["tests"].items())]
