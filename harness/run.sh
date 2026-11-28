#!/bin/sh
# Bản cho macOS/Linux/Git Bash của run.ps1: sh harness/run.sh <lệnh> [tham số]
PY="${PYTHON:-$(command -v python3 || command -v python)}"
exec "$PY" "$(dirname "$0")/lib/machine.py" "$@"
