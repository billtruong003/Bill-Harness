#!/bin/bash
# Thử harness trong 5 phút trên một project giả: tạo repo tạm, chép harness, chạy trọn phase ví dụ EX
# (task code có test, task tài liệu cần duyệt, cổng phase). Không đụng gì ngoài thư mục tạm.
#   bash examples/demo.sh [thư mục tạm]      (cần git, python 3.9+, pytest)
set -e
KIT="$(cd "$(dirname "$0")/.." && pwd)"
D="${1:-$(mktemp -d)/demo}"
rm -rf "$D"; mkdir -p "$D"; cd "$D"
step() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
H() { python harness/lib/machine.py "$@"; }
quiet_commit() { git add -A && git commit -q -m "$1" >/dev/null 2>&1 || true; }

step "1. Repo mới + chép harness"
git init -q -b main
git config user.name "Demo Owner"; git config user.email owner@example.com
git config core.autocrlf false
cp -r "$KIT/harness" harness
rm -rf harness/tests harness/__pycache__ harness/lib/__pycache__ harness/logs harness/state.json
printf '__pycache__/\n.pytest_cache/\n' > .gitignore
sed -i 's/"My Project"/"Demo Calc"/' harness/config.json
quiet_commit "harness: add harness"
H validate
H init
quiet_commit "harness: init state"

step "2. Task code: T-EX-01"
H next --phase EX
H start T-EX-01; quiet_commit "harness: start T-EX-01"
mkdir -p src tests
printf 'def add(a, b):\n    return a + b\n' > src/calc.py
printf 'import os, sys\nsys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))\nfrom calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n' > tests/test_calc.py
echo "-- post --dry khi chưa có file kết quả (đỏ là đúng):"
H post T-EX-01 --dry || true
printf '## Đã làm\nadd(a, b)\n## Kiểm tra\npytest: 1 passed\n## Lệch\nkhông\n## Chưa xong\nkhông\n' > harness/results/T-EX-01.md
echo "-- thêm file ngoài phạm vi (C-SCOPE đỏ là đúng):"
echo junk > stray.txt; H post T-EX-01 --dry || true; rm stray.txt
H post T-EX-01
bash harness/tools/fin.sh T-EX-01 "hàm cộng" 2>/dev/null | tail -2

step "3. Task cần người duyệt: T-EX-02"
H start T-EX-02; quiet_commit "harness: start T-EX-02"
mkdir -p docs; printf '# calc\n## Cách dùng\nadd(2, 3)\n## Giới hạn\nchỉ số\n' > docs/calc.md
printf '## Đã làm\ntài liệu\n## Kiểm tra\npost dry\n## Lệch\nkhông\n## Chưa xong\nchờ duyệt\n' > harness/results/T-EX-02.md
H post T-EX-02 || echo "(mã 3 = chờ người)"
bash harness/tools/fin.sh T-EX-02 "tài liệu" 2>/dev/null | tail -2

step "4. Duyệt do AI ký thì không tính"
printf '{"reviewer": "Owner", "date": "2026-11-28", "items": {"doc-read": {"note": "ok"}}}' > harness/approvals/T-EX-02.json
git add harness/approvals/T-EX-02.json; git commit -q -m "duyệt T-EX-02

Co-Authored-By: Claude <noreply@anthropic.com>"
H audit --phase EX
echo "-- người duyệt tự commit lại:"
git commit -q --amend -m "duyệt T-EX-02"
H audit --phase EX
quiet_commit "harness: audit EX"

step "5. Cổng phase: T-EX-GATE"
H start T-EX-GATE; quiet_commit "harness: start T-EX-GATE"
H gate EX
printf '## Đã làm\nbáo cáo cổng\n## Kiểm tra\naudit xanh\n## Lệch\nkhông\n## Chưa xong\nchờ duyệt cổng\n' > harness/results/T-EX-GATE.md
H post T-EX-GATE || echo "(mã 3 = chờ người)"
quiet_commit "T-EX-GATE: báo cáo cổng"
echo "-- tích hợp cổng chưa duyệt (bị từ chối là đúng):"
H integrate T-EX-GATE || true
printf '{"reviewer": "Owner", "date": "2026-11-28", "items": {"gate": {"note": "phase ổn"}}}' > harness/approvals/T-EX-GATE.json
git add harness/approvals/T-EX-GATE.json; git commit -q -m "duyệt cổng EX"
H post T-EX-GATE
bash harness/tools/fin.sh T-EX-GATE "cổng EX" 2>/dev/null | tail -2

step "6. Kết quả"
H report
H status
git log --oneline | head -20
echo
echo "Project demo ở: $D"
