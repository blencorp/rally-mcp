#!/usr/bin/env bash
# PostToolUse(Write|Edit): run the test suite when a src/ or tests/ Python file
# changes. The suite is respx-mocked (no network) and runs in well under a
# second, so this is cheap. Non-blocking: on failure it feeds a summary back to
# the model as additional context rather than interrupting the turn.
input=$(cat)
file=$(printf '%s' "$input" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))' 2>/dev/null)
[ -n "$file" ] || exit 0
case "$file" in *.py) ;; *) exit 0 ;; esac
case "$file" in
  */src/*|*/tests/*|src/*|tests/*) ;;
  *) exit 0 ;;
esac

cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
py="./.venv/bin/pytest"
[ -x "$py" ] || py="$(command -v pytest 2>/dev/null)"
[ -n "$py" ] || exit 0

out=$("$py" -q 2>&1)
status=$?
[ "$status" -eq 0 ] && exit 0

summary=$(printf '%s\n' "$out" | tail -20)
python3 - "$summary" <<'PY'
import json, sys
print(json.dumps({
    "hookSpecificOutput": {
        "hookEventName": "PostToolUse",
        "additionalContext": "The test suite is currently failing (`pytest -q`):\n" + sys.argv[1],
    }
}))
PY
exit 0
