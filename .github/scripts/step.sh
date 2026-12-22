# shellcheck shell=bash
# `step` echoes a command's output and, on failure, re-emits its last 40 lines as an
# error annotation so failures are readable through the check-runs API.
step() {
  local log rc=0
  log=$(mktemp)
  "$@" >"$log" 2>&1 || rc=$?
  cat "$log"
  if [ "$rc" -ne 0 ]; then
    local tail
    tail=$(tail -n 40 "$log" | cut -c1-300 | sed 's/%/%25/g' | awk '{printf "%s%%0A", $0}')
    echo "::error title=Failed (exit $rc): $1 $2 $3 $4::${tail}"
  fi
  return "$rc"
}
