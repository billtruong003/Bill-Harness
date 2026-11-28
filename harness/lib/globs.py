"""Path patterns used for task file ownership. '**' crosses folders, '*' stays inside one."""
import re
from functools import lru_cache


def norm(path):
    p = path.replace(chr(92), "/").strip()
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


@lru_cache(maxsize=None)
def _regex(pattern):
    p = norm(pattern)
    out, i = [], 0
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


def match(path, pattern):
    return bool(_regex(pattern).match(norm(path)))


def match_any(path, patterns):
    return any(match(path, p) for p in patterns)


def static_prefix(pattern):
    p = norm(pattern)
    for i, ch in enumerate(p):
        if ch in "*?":
            return p[:i]
    return p


def overlap(a, b):
    """Conservative: True when two patterns could name the same file."""
    a, b = norm(a), norm(b)
    wild_a, wild_b = any(c in a for c in "*?"), any(c in b for c in "*?")
    if not wild_a and not wild_b:
        return a.lower() == b.lower()
    if not wild_a:
        return match(a, b)
    if not wild_b:
        return match(b, a)
    pa, pb = static_prefix(a).lower(), static_prefix(b).lower()
    return pa.startswith(pb) or pb.startswith(pa)


def overlaps(set_a, set_b):
    return sorted({(a, b) for a in set_a for b in set_b if overlap(a, b)})
