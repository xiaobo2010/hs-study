#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

RESULTS=()

run_step() {
  local name="$1"
  shift
  echo ""
  echo "=== [STEP] $name ==="
  set +e
  "$@"
  local rc=$?
  set -e
  echo "=== [STEP] $name exit code: $rc ==="
  if [ "$rc" -eq 0 ]; then
    RESULTS+=("PASS: $name")
  else
    RESULTS+=("FAIL: $name (exit $rc)")
  fi
  return "$rc"
}

overall=0
run_step "backend-pytest-quick" bash -c 'cd backend && .venv/bin/python -m pytest -q tests/test_contract_admin.py' || overall=1
run_step "frontend-vue-tsc" ./node_modules/.bin/vue-tsc --noEmit || overall=1

echo ""
echo "=== CI QUICK SUMMARY ==="
for line in "${RESULTS[@]}"; do
  echo "$line"
done
if [ "$overall" -eq 0 ]; then
  echo "CI RESULT: PASS"
else
  echo "CI RESULT: FAIL"
fi
exit "$overall"
