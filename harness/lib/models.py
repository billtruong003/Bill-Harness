"""Core data models and constants for Bill Harness."""
from dataclasses import dataclass, field
from typing import Any

PASS = 0
FAIL = 1
ERROR = 2
PENDING = 3

DONE_STATUSES = ("integrated", "not-applicable")
OPEN_STATUSES = ("running", "red", "green", "pending-human")
RESULT_SECTIONS = ("đã làm", "kiểm tra", "lệch", "chưa xong")

STATUS_SHORT = {
    "todo": "chưa",
    "running": "đang",
    "red": "đỏ",
    "green": "xanh",
    "pending-human": "chờ người",
    "integrated": "xong",
    "escalated": "kẹt",
    "not-applicable": "bỏ",
}

EXIT_MARKS = {
    PASS: "ĐẠT ",
    FAIL: "ĐỎ  ",
    ERROR: "LỖI ",
    PENDING: "CHỜ ",
}


class CheckError(Exception):
    """Raised when a check cannot run because of a missing tool or broken environment."""


@dataclass
class CheckResult:
    """Outcome of a single check. Supports dict-style access for JSON serialization and tests."""

    id: str
    exit: int
    summary: str
    detail: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    criterion: int = 0

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "exit": self.exit,
            "summary": self.summary,
            "detail": list(self.detail),
        }
        if self.criterion:
            data["criterion"] = self.criterion
        else:
            data["criterion"] = 0
        if self.meta:
            data["meta"] = dict(self.meta)
        return data

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def __setitem__(self, key: str, value: Any) -> None:
        setattr(self, key, value)

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)


def make_result(
    cid: str,
    code: int,
    summary: str,
    detail: list[str] | None = None,
    meta: dict[str, Any] | None = None,
) -> CheckResult:
    return CheckResult(
        id=cid,
        exit=code,
        summary=summary,
        detail=list(detail) if detail else [],
        meta=dict(meta) if meta else {},
    )
