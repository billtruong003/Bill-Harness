#!/bin/sh
# Bill Harness CLI wrapper (macOS/Linux/Git Bash). Logic lives in lib/cli.py.
PY="${PYTHON:-$(command -v python3 || command -v python)}"
exec "$PY" "$(dirname "$0")/lib/cli.py" "$@"
