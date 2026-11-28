#!/bin/bash
# Sau khi post xanh (hoặc chỉ chờ người): commit phần còn lại của task, tích hợp, commit trạng thái harness.
#   bash harness/tools/fin.sh T-ID "tiêu đề"
# Đồng tác giả trong commit: biến HARNESS_COAUTHOR. Chưa đặt thì dùng dòng của Claude; đặt rỗng thì không ghi dòng nào.
set -e
cd "$(dirname "$0")/../.."
COAUTHOR="${HARNESS_COAUTHOR-Claude Fable 5.2 <noreply@anthropic.com>}"
msg() { if [ -n "$COAUTHOR" ]; then printf '%s\n\nCo-Authored-By: %s\n' "$1" "$COAUTHOR"; else printf '%s\n' "$1"; fi; }
# Line endings as the repository wants them, so git prints no "LF will be replaced" remarks.
git add -A --renormalize . >/dev/null 2>&1 || true
if [ -n "$(git status --porcelain)" ]; then
  git add -A
  git commit -q -m "$(msg "$1: $2")"
fi
"${PYTHON:-python}" harness/lib/machine.py integrate "$1" 2>&1 | tail -3
git add -A
git commit -q -m "$(msg "harness: state after $1")" || true
git log --oneline -2 | cat
git status --short | head
