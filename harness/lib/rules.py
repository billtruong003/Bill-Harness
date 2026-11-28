"""Lessons become rules. lessons.md is append-only; rules.gen.md is generated from it.

  python harness/lib/rules.py add --task T-N2-05 --check C-SCOPE --kind scope --symptom "..." --cause "..." --fix "..."
  python harness/lib/rules.py gen | lint
A lesson becomes a rule when its Check column names the check or harness file that enforces it.
A fix starting with "(giải quyết" marks a lesson that needs no standing rule."""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
KINDS = ("compile", "scope", "check", "perf", "isolate", "process", "engine", "server", "harness", "note")
HEADER = "| Mã | Task | Check | Lớp | Triệu chứng | Nguyên nhân gốc | Cách sửa | Lần |\n|---|---|---|---|---|---|---|---|\n"
ROW_RE = re.compile(r"^\| (L-\d{4}) \|")


def lessons_path(harness=HARNESS):
    return os.path.join(harness, "lessons.md")


def read(harness=HARNESS):
    rows = []
    path = lessons_path(harness)
    if not os.path.exists(path):
        return rows
    with open(path, encoding="utf8") as f:
        for line in f:
            if ROW_RE.match(line):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if len(cells) == 8:
                    rows.append(dict(zip(("code", "task", "check", "kind", "symptom", "cause", "fix", "count"), cells)))
    return rows


def lint(rows):
    bad, seen = [], set()
    for r in rows:
        if r["code"] in seen:
            bad.append(f"{r['code']}: mã trùng")
        seen.add(r["code"])
        if r["kind"] not in KINDS:
            bad.append(f"{r['code']}: lớp '{r['kind']}' không hợp lệ")
        if not r["fix"]:
            bad.append(f"{r['code']}: thiếu cách sửa")
    return bad


def add(harness, task, check, kind, symptom, cause, fix):
    rows = read(harness)
    code = "L-%04d" % (max([int(r["code"][2:]) for r in rows] + [0]) + 1)
    clean = lambda s: " ".join(str(s).replace("|", "/").split())
    path = lessons_path(harness)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf8") as f:
            f.write("# Lessons\n\nChỉ thêm dòng, không sửa hay xoá dòng cũ. Thêm bằng `python harness/lib/rules.py add ...`.\n"
                    "Sửa một bài học: thêm dòng mới trỏ về mã cũ ở cột Cách sửa.\n\n" + HEADER)
    with open(path, "a", encoding="utf8") as f:
        f.write(f"| {code} | {clean(task)} | {clean(check)} | {kind} | {clean(symptom)} | {clean(cause)} | {clean(fix)} | 1 |\n")
    return code


def gen(harness=HARNESS):
    rows = read(harness)
    out = ["# Quy tắc sinh từ lessons", "",
           "Sinh tự động bởi `python harness/lib/rules.py gen`. Đừng sửa tay. Mỗi rule ghi nơi thi hành nó.", ""]
    n = 0
    for r in rows:
        if not r["check"] or r["check"] == "-" or r["fix"].startswith("(giải quyết"):
            continue
        out.append(f"- **{r['code']} [{r['check']}]** {r['fix']} Lý do: {r['cause']}")
        n += 1
    with open(os.path.join(harness, "rules.gen.md"), "w", encoding="utf8") as f:
        f.write("\n".join(out) + "\n")
    return n


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    for flag in ("--task", "--check", "--kind", "--symptom", "--cause", "--fix"):
        a.add_argument(flag, required=True)
    sub.add_parser("gen"); sub.add_parser("lint")
    args = ap.parse_args(argv)
    if args.cmd == "add":
        if args.kind not in KINDS:
            print("lớp phải là một trong:", ", ".join(KINDS)); return 1
        print(add(HARNESS, args.task, args.check, args.kind, args.symptom, args.cause, args.fix))
        gen()
        return 0
    if args.cmd == "gen":
        print(gen(), "rule")
        return 0
    bad = lint(read())
    for b in bad:
        print("-", b)
    print(len(read()), "lesson,", len(bad), "lỗi")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8", errors="replace")
    sys.exit(main())
