#!/bin/bash
# Chạy test Unity ở batch mode rồi in kết quả từng test (đỏ kèm lời báo).
#   bash harness/tools/ut.sh PlayMode|EditMode "<testFilter>" ["<testCategory>"]
# Ví dụ: ut.sh PlayMode "Game.Tests.HudTests"
#        ut.sh PlayMode "Game.Tests" "!Network;!Playtest"
#        ut.sh PlayMode "Game.Tests.Clip18"   (clip [Explicit]: gọi đúng tên lớp)
# Kết quả ở harness/logs/ut/. Đặt file này ở harness/tools/.
#   - Editor đang mở sẵn trên project (Unity Pipeline) thì đóng nó cho lượt batch rồi mở lại sau. Chạy nhanh vài
#     test thì dùng lt.sh (chạy ngay trong Editor đang mở, không khởi động Unity).
#   - Unity treo lúc thoát sau khi đã ghi kết quả (26/11: 75 phút) thì bị diệt sau 90 s file kết quả đứng yên.
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/harness/logs/ut"; mkdir -p "$OUT"
UNITY="${UNITY_EXE:-$(python -c "import json,os,sys; print(os.path.expandvars(json.load(open(sys.argv[1]))['unity']))" "$ROOT/harness/config.json")}"
CLI="$LOCALAPPDATA/Unity/bin/unity.exe"
WIN_ROOT="$(cygpath -w "$ROOT" 2>/dev/null || echo "$ROOT")"
# Unity batch là một Editor thứ hai (8 GB trở lên): chỉ chạy khi còn đủ RAM. UT_NEED_GB đổi ngưỡng, RAM_GUARD=0 bỏ qua.
bash "$ROOT/harness/tools/ram_guard.sh" "${UT_NEED_GB:-16}" 300 || exit 3
# Mở lại Editor không cửa sổ (headless) khi config có "unity_headless": true hoặc UNITY_HEADLESS=1.
HEADLESS="${UNITY_HEADLESS:-$(python -c "import json,sys; print(1 if json.load(open(sys.argv[1])).get('unity_headless') else 0)" "$ROOT/harness/config.json" 2>/dev/null)}"
args=(-batchmode -projectPath "$WIN_ROOT" -runTests -testPlatform "$1" -testFilter "$2" -testResults "$OUT/ut.xml" -logFile "$OUT/ut.log")
[ -n "$3" ] && args+=(-testCategory "$3")
rm -f "$OUT/ut.xml"
reopen=0
if [ -f "$ROOT/Temp/UnityLockfile" ] && tasklist //FI "IMAGENAME eq Unity.exe" //NH | grep -q Unity.exe; then
  "$CLI" close "$WIN_ROOT" --timeout 60 --force --no-banner >/dev/null 2>&1
  for i in $(seq 1 60); do tasklist //FI "IMAGENAME eq Unity.exe" //NH | grep -q Unity.exe && [ -f "$ROOT/Temp/UnityLockfile" ] || break; sleep 2; done
  reopen=1
fi
"$UNITY" "${args[@]}" >/dev/null 2>&1 &
pid=$!
last=""; still=0
while kill -0 $pid 2>/dev/null; do
  sleep 3
  if [ -f "$OUT/ut.xml" ]; then
    now="$(stat -c '%s %Y' "$OUT/ut.xml")"
    if [ "$now" = "$last" ]; then still=$((still+3)); else still=0; last="$now"; fi
    if [ $still -ge 90 ]; then echo "Unity treo sau khi ghi kết quả: diệt"; kill $pid 2>/dev/null; taskkill //F //PID $(ps -p $pid -o winpid= 2>/dev/null) >/dev/null 2>&1; break; fi
  fi
done
wait $pid 2>/dev/null
echo "exit $?"
grep -E "error CS" "$OUT/ut.log" | sort -u | head -10
python - "$OUT/ut.xml" <<'PY'
import sys, collections, xml.etree.ElementTree as ET
try: r = ET.parse(sys.argv[1]).getroot()
except Exception as e: print("no results", e); sys.exit()
c = collections.Counter()
for t in r.iter("test-case"):
    res = t.get("result"); c[res] += 1
    if res != "Passed" or len(list(r.iter("test-case"))) <= 40:
        print(res, t.get("fullname"))
    if res != "Passed":
        m = t.find(".//message"); print("   ", (m.text or "")[:1500] if m is not None else "")
print(dict(c))
PY
# The Editor comes back before this script ends (27/11: it used to open in the background, and a harness post started
# right after met it half open: two Unitys on one project, 40 minutes lost).
if [ $reopen = 1 ]; then
  if [ "$HEADLESS" = 1 ]; then
    "$CLI" open "$WIN_ROOT" --batchmode --until-ready --timeout 600 --no-banner >/dev/null 2>&1
  else
    "$CLI" open "$WIN_ROOT" --no-banner >/dev/null 2>&1
  fi
  "$CLI" status --project-path "$WIN_ROOT" --until-ready --timeout 600 --no-banner >/dev/null 2>&1
fi
