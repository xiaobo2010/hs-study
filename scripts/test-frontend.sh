#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

TSC_BIN="$REPO_ROOT/node_modules/.bin/tsc"
SHIM="$REPO_ROOT/tests/frontend/vue-shim.d.ts"
TEST_DIR="$REPO_ROOT/tests/frontend"

fail() {
  echo "[frontend-tests] $*" >&2
  exit 1
}

[ -x "$TSC_BIN" ] || fail "未找到 tsc（$TSC_BIN），请先执行 pnpm install --frozen-lockfile"
[ -f "$SHIM" ] || fail "缺少 .vue 类型声明（$SHIM）"

if [ "$#" -gt 0 ]; then
  TEST_FILES=()
  for name in "$@"; do
    candidate="$TEST_DIR/$(basename "$name")"
    [ -f "$candidate" ] || fail "未找到测试文件：$name"
    TEST_FILES+=("$candidate")
  done
else
  mapfile -t TEST_FILES < <(find "$TEST_DIR" -maxdepth 1 -type f -name '*.test.ts' | LC_ALL=C sort)
fi
TEST_COUNT=${#TEST_FILES[@]}
[ "$TEST_COUNT" -gt 0 ] || fail "未找到任何 tests/frontend/*.test.ts"

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/hs-study-frontend-tests.XXXXXX")"
cleanup() {
  rm -rf "$WORK_DIR"
}
trap cleanup EXIT

OUT_DIR="$WORK_DIR/out"
TS_LOG="$WORK_DIR/tsc.log"
mkdir -p "$OUT_DIR"

{
  echo '{'
  echo '  "compilerOptions": {'
  echo '    "target": "ES2022",'
  echo '    "module": "CommonJS",'
  echo '    "moduleResolution": "node",'
  echo '    "lib": ["ES2022", "DOM", "DOM.Iterable"],'
  echo '    "esModuleInterop": true,'
  echo '    "skipLibCheck": true,'
  echo '    "strict": true,'
  echo '    "noEmitOnError": false,'
  echo "    \"baseUrl\": \"$REPO_ROOT\","
  echo '    "paths": { "@/*": ["src/*"] },'
  echo "    \"typeRoots\": [\"$REPO_ROOT/node_modules/@types\"],"
  echo "    \"outDir\": \"$OUT_DIR\""
  echo '  },'
  echo '  "files": ['
  printf '    "%s",\n' "$SHIM"
  for i in "${!TEST_FILES[@]}"; do
    if [ "$i" -eq "$((TEST_COUNT - 1))" ]; then
      printf '    "%s"\n' "${TEST_FILES[$i]}"
    else
      printf '    "%s",\n' "${TEST_FILES[$i]}"
    fi
  done
  echo '  ]'
  echo '}'
} >"$WORK_DIR/tsconfig.json"

echo "[frontend-tests] Node $(node --version)，编译 $TEST_COUNT 个测试文件"
set +e
"$TSC_BIN" -p "$WORK_DIR/tsconfig.json" >"$TS_LOG" 2>&1
TSC_RC=$?
set -e

if [ "$TSC_RC" -ne 0 ]; then
  ERROR_LINES="$(grep -E 'error TS[0-9]+' "$TS_LOG" || true)"
  if [ -z "$ERROR_LINES" ]; then
    cat "$TS_LOG" >&2
    fail "tsc 退出码 $TSC_RC 但日志中没有 error TS 行，fail closed"
  fi
  UNEXPECTED="$(printf '%s\n' "$ERROR_LINES" | grep -vE '^src/lib/mode\.ts\([0-9]+,[0-9]+\): error TS1343: ' || true)"
  if [ -n "$UNEXPECTED" ]; then
    cat "$TS_LOG" >&2
    fail "测试编译失败：存在允许范围之外的错误"
  fi
  ALLOWED_COUNT="$(printf '%s\n' "$ERROR_LINES" | grep -cE '^src/lib/mode\.ts\([0-9]+,[0-9]+\): error TS1343: ' || true)"
  if [ "${ALLOWED_COUNT:-0}" -lt 1 ]; then
    cat "$TS_LOG" >&2
    fail "tsc 非零退出但未找到预期的 TS1343 诊断，fail closed"
  fi
  echo "[frontend-tests] 容忍 TS1343（src/lib/mode.ts 的 import.meta，仅浏览器构建使用）"
fi

EMITTED_DIR="$OUT_DIR/tests/frontend"
EMITTED_COUNT=$(find "$EMITTED_DIR" -maxdepth 1 -type f -name '*.test.js' | wc -l | tr -d ' ')
if [ "$EMITTED_COUNT" -ne "$TEST_COUNT" ]; then
  cat "$TS_LOG" >&2
  fail "编译产物不完整：$EMITTED_COUNT/$TEST_COUNT"
fi

node - "$OUT_DIR" <<'NODE'
const fs = require('node:fs')
const path = require('node:path')
const root = process.argv[2]
let patched = 0
function walk(dir) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) {
      walk(full)
      continue
    }
    if (!entry.name.endsWith('.js')) continue
    const source = fs.readFileSync(full, 'utf8')
    if (!source.includes('import.meta')) continue
    const next = source.replace(/import\.meta\.env/g, 'process.env')
    if (next.includes('import.meta')) {
      console.error(`[frontend-tests] CJS 输出中残留无法处理的 import.meta：${path.relative(root, full)}`)
      process.exit(1)
    }
    fs.writeFileSync(full, next)
    patched += 1
  }
}
walk(root)
if (patched > 0) {
  console.log(`[frontend-tests] 已将 import.meta.env 替换为 process.env：${patched} 个文件`)
}
NODE

cat >"$WORK_DIR/alias-hook.cjs" <<'NODE'
const Module = require('node:module')
const path = require('node:path')
const srcRoot = path.join(__dirname, 'out', 'src')
const originalResolve = Module._resolveFilename
Module._resolveFilename = function (request, ...rest) {
  if (typeof request === 'string' && request.startsWith('@/')) {
    return originalResolve.call(this, path.join(srcRoot, request.slice(2)), ...rest)
  }
  return originalResolve.call(this, request, ...rest)
}
NODE

echo "[frontend-tests] 运行 node --test（$TEST_COUNT 个文件）"
NODE_OPTIONS="--require=$WORK_DIR/alias-hook.cjs" \
  NODE_PATH="$REPO_ROOT/node_modules" \
  node --test "$EMITTED_DIR"/*.test.js
