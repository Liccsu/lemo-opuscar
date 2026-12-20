#!/bin/sh
# Compatibility entry point for existing Claude Code and POSIX callers.
set -eu
script=$(dirname "$0")/setup.py
if [ "$#" -eq 0 ]; then set -- init; fi
for py in python3.12 python3.13 python3.11 python3 python; do
  if "$py" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    exec "$py" -X utf8 "$script" "$@"
  fi
done
if command -v uv >/dev/null; then
  exec uv run --no-project --python 3.12 "$script" "$@"
fi
echo "Python 3.11+ or uv is required for setup." >&2
exit 1
