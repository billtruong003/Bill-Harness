"""Path glob patterns used for task file ownership and generic checks.

'**' crosses folders; '*' stays inside one folder; '?' matches one non-slash char.
"""
import re
from functools import lru_cache
from typing import Iterable


def norm(path: str) -> str:
    p = path.replace("\\", "/").strip()
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


@lru_cache(maxsize=None)
def _regex(pattern: str) -> re.Pattern:
    p = norm(pattern)
    out: list[str] = []
    i = 0
    while i < len(p):
        if p.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif p.startswith("**", i):
            out.append(".*")
            i += 2
        elif p[i] == "*":
            out.append("[^/]*")
            i += 1
        elif p[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(p[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$", re.IGNORECASE)


def match(path: str, pattern: str) -> bool:
    return bool(_regex(pattern).match(norm(path)))


def match_any(path: str, patterns: Iterable[str]) -> bool:
    return any(match(path, p) for p in patterns)


def static_prefix(pattern: str) -> str:
    p = norm(pattern)
    for i, ch in enumerate(p):
        if ch in "*?":
            return p[:i]
    return p


def _has_wildcard(pattern: str) -> bool:
    return "*" in pattern or "?" in pattern


def overlap(a: str, b: str) -> bool:
    """Conservative overlap check: True when two path patterns can match the same file."""
    a, b = norm(a), norm(b)
    wild_a, wild_b = _has_wildcard(a), _has_wildcard(b)
    if not wild_a and not wild_b:
        return a.lower() == b.lower()
    if not wild_a:
        return match(a, b)
    if not wild_b:
        return match(b, a)
    pa, pb = static_prefix(a).lower(), static_prefix(b).lower()
    return pa.startswith(pb) or pb.startswith(pa)


def overlaps(set_a: Iterable[str], set_b: Iterable[str]) -> list[tuple[str, str]]:
    return sorted({(a, b) for a in set_a for b in set_b if overlap(a, b)})


def touches_patterns(files: Iterable[str], patterns: Iterable[str]) -> bool:
    """True if any path/pattern in files can match any pattern in patterns."""
    pat_list = list(patterns)
    if not pat_list:
        return False
    return any(overlap(f, p) for f in files for p in pat_list)
