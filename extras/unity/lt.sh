#!/bin/bash
# Chạy test ngay trong Editor đang mở sẵn trên project (Unity Pipeline), không khởi động
# Unity mới. Kết quả in như ut.sh, lưu ở harness/logs/ut/lt.json.
#   bash harness/tools/lt.sh "<một mẫu tên, khớp một phần>" [playmode|editor] [explicit]
# Ví dụ: lt.sh HudTests              lt.sh "HudTests.ShowsHealth"
#        lt.sh Clip43 playmode explicit  (clip: Editor có cửa sổ nên quay bằng Unity Recorder)
# Editor chưa mở thì mở bằng: "$LOCALAPPDATA/Unity/bin/unity.exe" open <thư mục project>
# Bản cuối cho harness vẫn chạy batch (ut.sh, run.ps1 post): một process sạch, đủ cả nhóm test.
# Exit: 0 xong (đọc kết quả in ra), 2 không bắt đầu được, 3 thiếu RAM, 4 lượt chạy chết và đã bị huỷ.
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/harness/logs/ut"; mkdir -p "$OUT"
CLI="$LOCALAPPDATA/Unity/bin/unity.exe"
P="$(cygpath -m "$ROOT" 2>/dev/null || echo "$ROOT")"
MODE="${2:-playmode}"
EXPLICIT=false; [ "$3" = "explicit" ] && EXPLICIT=true
common=(--project-path "$P" --no-banner --caller plugin --skill unity-cli)
READ="$ROOT/harness/tools/lt_read.py"
# Máy gần hết RAM thì chờ (một lượt play mode tốn thêm vài GB). LT_NEED_GB đổi ngưỡng, RAM_GUARD=0 bỏ qua.
bash "$ROOT/harness/tools/ram_guard.sh" "${LT_NEED_GB:-12}" 120 || exit 3

# Right after a compile the Editor reloads its scripts and the Pipeline does not answer for a while: wait (2 min).
for i in $(seq 1 40); do
  "$CLI" command test status "${common[@]}" --format json > "$OUT/lt_before.json" 2>/dev/null
  grep -q "EDITOR_NOT_RUNNING" "$OUT/lt_before.json" || break
  sleep 3
done
# Bắt đầu một lượt đôi khi làm Editor dừng ở hộp thoại "Scene(s) Have Been Modified" (scene test tạm của lượt trước
# còn bẩn) và từ đó không trả lời gì. Hỏi trước scene nào đang bẩn: chỉ có scene tạm (không có đường dẫn) thì bấm
# "Don't Save" (dismiss_dialog.ps1); scene thật có thay đổi thì không bao giờ vứt ở đây, chỉ báo để người trả lời.
DIRTY=$("$CLI" command script eval "${common[@]}" 'var s = ""; for (int i = 0; i < UnityEngine.SceneManagement.SceneManager.sceneCount; i++) { var sc = UnityEngine.SceneManagement.SceneManager.GetSceneAt(i); if (sc.isDirty) s += (string.IsNullOrEmpty(sc.path) ? "TEMP:" : "REAL:") + sc.name + ";"; } return s;' 2>/dev/null | tr -d '\r\n')
"$CLI" command test run --mode "$MODE" --async-tests true --filter "$1" --include-explicit $EXPLICIT "${common[@]}" --format json > "$OUT/lt_start.json" 2>&1 &
RUNPID=$!
for i in $(seq 1 600); do
  kill -0 $RUNPID 2>/dev/null || break
  sleep 1
  if [ $i = 12 ] || [ $i = 40 ]; then
    case "$DIRTY" in
      *REAL:*) echo "lt.sh: Editor có thể đang chờ hộp thoại lưu và có scene thật đang sửa dở ($DIRTY): tự trả lời trong Editor" >&2 ;;
      *) command -v powershell >/dev/null 2>&1 && powershell -NoProfile -File "$ROOT/harness/tools/dismiss_dialog.ps1" 2>/dev/null | grep -i "pressed" >&2 ;;
    esac
  fi
done
wait $RUNPID 2>/dev/null
if grep -q '"success": *false\|"errors"' "$OUT/lt_start.json"; then cat "$OUT/lt_start.json"; exit 2; fi
# Một lần compile giữa lượt play mode làm reload domain, test framework văng lỗi (PlayModeRunTask / TestJobRunner
# NullReferenceException) và lượt đó chết, nhưng Pipeline vẫn báo "running" nên vòng chờ dưới đứng tới cả giờ.
# Giờ: thấy lỗi đó trong Editor.log sau lúc bắt đầu, hoặc log đứng yên LT_STALL giây (mặc định 900), thì huỷ lượt, exit 4.
LOG="${UNITY_EDITOR_LOG:-$LOCALAPPDATA/Unity/Editor/Editor.log}"
LOGAT=$(stat -c %s "$LOG" 2>/dev/null || echo 0); LASTSIZE=$LOGAT; LASTGROW=$SECONDS
dead() {
  "$CLI" command test cancel "${common[@]}" >/dev/null 2>&1
  "$CLI" status --until-ready "${common[@]}" --timeout 300 >/dev/null 2>&1
  echo "lt.sh: $1. Đã huỷ lượt chạy. Đừng sửa script hay asset khi test đang chạy; compile xong, chờ Editor sẵn sàng rồi chạy lại." >&2
  exit 4
}
seen=0
for i in $(seq 1 1800); do
  sleep ${LT_POLL:-2}
  "$CLI" command test status "${common[@]}" --format json > "$OUT/lt.json" 2>/dev/null
  state=$(python "$READ" state "$OUT/lt.json" "$OUT/lt_before.json")
  [ "$state" = "running" ] && seen=1
  if [ "$state" = "new" ] || { [ "$state" = "old" ] && [ $seen = 1 ]; }; then break; fi
  size=$(stat -c %s "$LOG" 2>/dev/null || echo 0)
  if [ "$size" -lt "$LOGAT" ]; then LOGAT=0; fi
  if [ "$size" != "$LASTSIZE" ]; then
    LASTSIZE=$size; LASTGROW=$SECONDS
    if tail -c +$((LOGAT + 1)) "$LOG" | grep -q "PlayModeRunTask.*MoveNext\|TestJobRunner.ExecuteStep () \[0x"; then
      dead "test runner bị văng (có lần compile/reload domain giữa lượt chạy?)"
    fi
  elif [ $((SECONDS - LASTGROW)) -ge "${LT_STALL:-900}" ]; then
    dead "Editor.log đứng yên ${LT_STALL:-900} s trong khi lượt chạy vẫn báo running"
  fi
done
python "$READ" print "$OUT/lt.json"
