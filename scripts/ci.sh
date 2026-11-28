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
run_step "backend-pytest" bash -c 'cd backend && .venv/bin/python -m pytest' || overall=1
run_step "frontend-vue-tsc" ./node_modules/.bin/vue-tsc --noEmit || overall=1
run_step "frontend-node-tests" bash scripts/test-frontend.sh || overall=1
run_step "frontend-build" env VITE_USE_MOCK=false npx vite build --mode production || overall=1

echo ""
echo "=== CI SUMMARY ==="
for line in "${RESULTS[@]}"; do
  echo "$line"
done
if [ "$overall" -eq 0 ]; then
  echo "CI RESULT: PASS"
else
  echo "CI RESULT: FAIL"
fi
exit "$overall"
