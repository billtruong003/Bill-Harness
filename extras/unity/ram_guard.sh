#!/bin/bash
# Trước khi chạy thứ nặng (Unity batch, play mode), xem RAM còn trống và chờ cho đủ. Không bao giờ tắt process nào.
# (Máy từng đơ khi hai Unity Editor và một test mạng chạy cùng lúc.)
#   bash harness/tools/ram_guard.sh <số_GB_cần> [số_giây_chờ]   exit 0: đủ; exit 3: chờ hết giờ vẫn thiếu
#   RAM_GUARD=0 để bỏ qua (máy không có powershell cũng tự bỏ qua).
NEED="${1:-8}"; WAIT="${2:-0}"
[ "${RAM_GUARD:-1}" = 0 ] && exit 0
command -v powershell >/dev/null 2>&1 || exit 0
free() { powershell -NoProfile -Command "[math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB,1)" | tr -d '\r'; }
t=0
while :; do
  F=$(free)
  if python -c "import sys; sys.exit(0 if float(sys.argv[1] or 0) >= float(sys.argv[2]) else 1)" "$F" "$NEED"; then exit 0; fi
  if [ "$t" -ge "$WAIT" ]; then
    echo "ram_guard: chỉ còn $F GB trống, cần $NEED GB. Process tốn nhất:" >&2
    powershell -NoProfile -Command "Get-Process | Group-Object Name | ForEach-Object { '{0,-22} {1,6:N1} GB' -f \$_.Name, ((\$_.Group | Measure-Object WorkingSet64 -Sum).Sum/1GB) } | Sort-Object { [double](\$_ -split '\s+')[-2] } -Descending | Select-Object -First 4" >&2
    exit 3
  fi
  sleep 15; t=$((t+15))
done
