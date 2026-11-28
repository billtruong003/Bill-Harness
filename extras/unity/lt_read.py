"""lt.sh helper: reads `unity command test status --format json`.
   lt_read.py state <now.json> <before.json>  -> running | new | old | none
   lt_read.py print <now.json>                -> results like ut.sh"""
import collections
import json
import sys


def load(path):
    try:
        with open(path, encoding="utf8") as f:
            d = json.load(f)
    except Exception:
        return None
    r = d.get("data", d) if isinstance(d, dict) and "success" in d else d
    return r.get("result", r) if isinstance(r, dict) else r


if sys.argv[1] == "state":
    now, before = load(sys.argv[2]), load(sys.argv[3])
    if not isinstance(now, dict):
        print("none")
    elif now.get("status") != "completed":
        print("running")
    else:
        print("new" if now != before else "old")
else:
    r = load(sys.argv[2]) or {}
    res = r.get("results") or []
    c = collections.Counter()
    for t in res:
        s = t.get("status")
        c[s] += 1
        if s != "Passed" or len(res) <= 40:
            print(s, t.get("fullName"))
        if s != "Passed" and t.get("message"):
            print("   ", t["message"][:1500])
    print(dict(c), "in %.1f s" % (r.get("duration") or 0))
