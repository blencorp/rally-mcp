#!/usr/bin/env bash
# PostToolUse(Write|Edit): ruff-autofix the edited Python file.
# Non-blocking — always exits 0. Prefers the project .venv, falls back to a
# ruff on PATH, and no-ops if neither is available (so teammates without a
# .venv aren't blocked).
input=$(cat)
file=$(printf '%s' "$input" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))' 2>/dev/null)
[ -n "$file" ] || exit 0
case "$file" in *.py) ;; *) exit 0 ;; esac
[ -f "$file" ] || exit 0

cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
ruff="./.venv/bin/ruff"
[ -x "$ruff" ] || ruff="$(command -v ruff 2>/dev/null)"
[ -n "$ruff" ] || exit 0

"$ruff" check --fix -q "$file" >/dev/null 2>&1 || true
exit 0
