#!/bin/bash
# Chạy test ngay trong Editor đang mở sẵn trên project (Unity Pipeline), không khởi động
# Unity mới. Kết quả in như ut.sh, lưu ở harness/logs/ut/lt.json.
#   bash harness/tools/lt.sh "<một mẫu tên, khớp một phần>" [playmode|editor] [explicit]
# Ví dụ: lt.sh HudTests              lt.sh "HudTests.ShowsHealth"
#        lt.sh Clip43 playmode explicit  (clip: Editor có cửa sổ nên quay bằng Unity Recorder)
# Editor chưa mở thì mở bằng: "$LOCALAPPDATA/Unity/bin/unity.exe" open <thư mục project>
# Bản cuối cho harness vẫn chạy batch (ut.sh, run.ps1 post): một process sạch, đủ cả nhóm test.
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/harness/logs/ut"; mkdir -p "$OUT"
CLI="$LOCALAPPDATA/Unity/bin/unity.exe"
P="$(cygpath -m "$ROOT" 2>/dev/null || echo "$ROOT")"
MODE="${2:-playmode}"
EXPLICIT=false; [ "$3" = "explicit" ] && EXPLICIT=true
common=(--project-path "$P" --no-banner --caller plugin --skill unity-cli)
READ="$ROOT/harness/tools/lt_read.py"

# Right after a compile the Editor reloads its scripts and the Pipeline does not answer for a while: wait (2 min).
for i in $(seq 1 40); do
  "$CLI" command test status "${common[@]}" --format json > "$OUT/lt_before.json" 2>/dev/null
  grep -q "EDITOR_NOT_RUNNING" "$OUT/lt_before.json" || break
  sleep 3
done
"$CLI" command test run --mode "$MODE" --async-tests true --filter "$1" --include-explicit $EXPLICIT "${common[@]}" --format json > "$OUT/lt_start.json" 2>&1
if grep -q '"success": *false\|"errors"' "$OUT/lt_start.json"; then cat "$OUT/lt_start.json"; exit 2; fi
seen=0
for i in $(seq 1 1800); do
  sleep ${LT_POLL:-2}
  "$CLI" command test status "${common[@]}" --format json > "$OUT/lt.json" 2>/dev/null
  state=$(python "$READ" state "$OUT/lt.json" "$OUT/lt_before.json")
  [ "$state" = "running" ] && seen=1
  if [ "$state" = "new" ] || { [ "$state" = "old" ] && [ $seen = 1 ]; }; then break; fi
done
python "$READ" print "$OUT/lt.json"
