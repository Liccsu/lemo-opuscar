#!/bin/sh
# Preserve the original shell entry point. PowerShell can run python -X utf8 tools/fetch.py directly.
set -e
cd "$(dirname "$0")/.."
if [ -x .venv/bin/python ]; then PY=.venv/bin/python
elif [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe
elif python3 -V >/dev/null 2>&1; then PY=python3
elif python -V >/dev/null 2>&1; then PY=python
else echo "✗ Python 3 is needed to run this script" >&2; exit 1; fi
exec "$PY" -X utf8 tools/fetch.py "$@"
