#!/usr/bin/env bash
set -Eeuo pipefail

REL="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/hs-release-tests-XXXXXX")"
PASS=0
FAIL=0

cleanup() {
  rm -rf -- "$WORK"
}
trap cleanup EXIT

pass() {
  PASS=$((PASS + 1))
  printf 'ok - %s\n' "$1"
}

fail() {
  FAIL=$((FAIL + 1))
  printf 'not ok - %s\n' "$1" >&2
}

check() {
  local desc="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    pass "$desc"
  else
    fail "$desc"
  fi
}

check_log() {
  local desc="$1" pattern="$2" file="$3"
  if grep -Fq "$pattern" "$file"; then
    pass "$desc"
  else
    fail "$desc"
  fi
}

check_absent() {
  local desc="$1" pattern="$2" file="$3"
  if grep -Fxq "$pattern" "$file"; then
    fail "$desc"
  else
    pass "$desc"
  fi
}

free_port() {
  python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()'
}

port_open() {
  python3 - "$1" <<'PY'
import socket, sys
sock = socket.socket()
sock.settimeout(0.5)
sys.exit(0 if sock.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)
PY
}

make_fixture() {
  local ver="$1" ts="$2" base="$3"
  FX_BASE="$base"
  FX_UPLOAD="$base/upload"
  FX_VENV="$base/venv"
  FX_BUILD="$base/build"
  mkdir -p "$FX_UPLOAD" "$FX_VENV/bin" \
    "$FX_BUILD/backend/app" "$FX_BUILD/backend/alembic/versions" \
    "$FX_BUILD/data/seeds" "$FX_BUILD/dist/assets/icons"

  cat > "$FX_BUILD/backend/app/main.py" <<EOF
app = FastAPI(title="fixture", version="$ver")
EOF
  cat > "$FX_BUILD/backend/pyproject.toml" <<EOF
[project]
name = "fixture-backend"
version = "$ver"
EOF
  printf '[alembic]\nscript_location = alembic\n' > "$FX_BUILD/backend/alembic.ini"
  printf 'revision = "0001"\n' > "$FX_BUILD/backend/alembic/versions/0001_init.py"
  printf '{"fixture": true}\n' > "$FX_BUILD/data/seeds/sample.json"

  printf '<html>fixture %s</html>\n' "$ver" > "$FX_BUILD/dist/index.html"
  printf 'self.addEventListener("fetch", () => {});\n' > "$FX_BUILD/dist/sw.js"
  printf 'console.log("fixture %s");\n' "$ver" > "$FX_BUILD/dist/assets/app.js"
  printf 'icon\n' > "$FX_BUILD/dist/assets/icons/icon.txt"

  ( cd "$FX_BUILD/backend" && tar -czf "$FX_UPLOAD/backend-$ver-source.tar.gz" . )
  ( cd "$FX_BUILD/data" && tar -czf "$FX_UPLOAD/data-seeds-$ver.tar.gz" seeds )
  ( cd "$FX_BUILD/dist" && tar -czf "$FX_UPLOAD/frontend-$ver-dist.tar.gz" . )
  ( cd "$FX_BUILD/dist" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum ) > "$FX_UPLOAD/dist-files.SHA256SUMS"

  local dist_files index_hash sw_hash
  dist_files="$(wc -l < "$FX_UPLOAD/dist-files.SHA256SUMS" | tr -d '[:space:]')"
  index_hash="$(sha256sum "$FX_BUILD/dist/index.html" | cut -d' ' -f1)"
  sw_hash="$(sha256sum "$FX_BUILD/dist/sw.js" | cut -d' ' -f1)"
  {
    echo "dist_files=$dist_files"
    echo "seed_files=1"
    echo "index_html_sha256=$index_hash"
    echo "sw_sha256=$sw_hash"
  } > "$FX_UPLOAD/PACKAGE.txt"
  {
    echo "package=hs-study"
    echo "version=$ver"
    echo "ts=$ts"
    echo "git_head=0000000000000000000000000000000000000000"
    echo "git_branch=test"
    echo "dirty_files=0"
    echo "packaged_at=2026-11-25T00:00:00+08:00"
  } > "$FX_UPLOAD/SOURCE.txt"
  ( cd "$FX_UPLOAD" && sha256sum "backend-$ver-source.tar.gz" "data-seeds-$ver.tar.gz" "frontend-$ver-dist.tar.gz" ) > "$FX_UPLOAD/SHA256SUMS"

  ln -s "$(command -v python3)" "$FX_VENV/bin/python"
  cat > "$FX_VENV/bin/uvicorn" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[ "${SCHEMA_AUTO_CREATE:-}" = "true" ]
[ "${COOKIE_SECURE:-}" = "false" ]
[ -z "${REDIS_URL:-}" ]
case "${DATABASE_URL:-}" in
  sqlite+aiosqlite:///*"${TMPDIR:?}"*) ;;
  *) exit 10 ;;
esac
exec python3 - <<'PY'
import json, os, re
from http.server import BaseHTTPRequestHandler, HTTPServer
port = int(os.environ["APP_PORT"])
with open("app/main.py", encoding="utf-8") as handle:
    version = re.search(r'version="([0-9]+\.[0-9]+\.[0-9]+)"', handle.read()).group(1)
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/healthz":
            body = {"status": "ok", "port": port}
        elif self.path == "/openapi.json":
            body = {"info": {"version": version}, "paths": {"/api/v1/ping": {}}}
        else:
            self.send_response(404)
            self.end_headers()
            return
        payload = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
    def log_message(self, fmt, *args):
        pass
HTTPServer(("127.0.0.1", port), Handler).serve_forever()
PY
EOF
  chmod 0755 "$FX_VENV/bin/uvicorn"
}

make_package_fixture() {
  local ver="$1" base="$2"
  PKG_ROOT="$base/root"
  PKG_OUT="$base/out"
  mkdir -p "$PKG_ROOT/backend/app" "$PKG_ROOT/backend/alembic/versions" \
    "$PKG_ROOT/data/seeds/math/gaokao/release" "$PKG_ROOT/dist"

  printf 'app = FastAPI(title="fixture", version="%s")\n' "$ver" > "$PKG_ROOT/backend/app/main.py"
  printf '[project]\nname = "fixture-backend"\nversion = "%s"\n' "$ver" > "$PKG_ROOT/backend/pyproject.toml"
  printf '[alembic]\nscript_location = alembic\n' > "$PKG_ROOT/backend/alembic.ini"
  printf 'revision = "0001"\n' > "$PKG_ROOT/backend/alembic/versions/0001_init.py"
  printf '{"sample": true}\n' > "$PKG_ROOT/data/seeds/sample.json"
  printf '{"audit": "only"}\n' > "$PKG_ROOT/data/seeds/math/gaokao/questions_20261123.jsonl"
  printf '# attribution\n' > "$PKG_ROOT/data/seeds/math/gaokao/ATTRIBUTION.md"
  printf '{"files": {}}\n' > "$PKG_ROOT/data/seeds/math/gaokao/manifest.json"
  printf '{"release": "manifest"}\n' > "$PKG_ROOT/data/seeds/math/gaokao/release/manifest.release.json"
  printf '{"release": true}\n' > "$PKG_ROOT/data/seeds/math/gaokao/release/questions_20261123_release.jsonl"
  printf '<html>fixture %s</html>\n' "$ver" > "$PKG_ROOT/dist/index.html"
  printf 'self.addEventListener("fetch", () => {});\n' > "$PKG_ROOT/dist/sw.js"

  git -C "$PKG_ROOT" init -q
  git -C "$PKG_ROOT" -c user.name=fixture -c user.email=fixture@example.invalid add -A
  git -C "$PKG_ROOT" -c user.name=fixture -c user.email=fixture@example.invalid commit -qm fixture
}

for f in "$REL/prepare-backend.sh" "$REL/prepare-frontend.sh" "$REL/staging-backend.sh" "$REL/package.sh" "$REL/tests/run-tests.sh"; do
  if [ -f "$f" ] && bash -n "$f"; then
    pass "bash -n $(basename "$f")"
  else
    fail "bash -n $(basename "$f")"
  fi
done

TS="20261125-120000"

make_fixture 9.9.9 "$TS" "$WORK/fx999"
RELEASES="$WORK/releases999"
STAGE_TMP="$WORK/tmp999"
mkdir -p "$RELEASES" "$STAGE_TMP"
LOG_DRY="$WORK/backend-dry.log"
if env HS_RELEASES_ROOT="$RELEASES" HS_STAGE_PORT=auto HS_STAGE_TMP_ROOT="$STAGE_TMP" \
  HS_SERVICE_USER="$(id -un)" HS_SERVICE_GROUP="$(id -gn)" \
  bash "$REL/prepare-backend.sh" 9.9.9 "$TS" "$FX_UPLOAD" "$FX_VENV" >"$LOG_DRY" 2>&1; then
  pass "backend dry-run exits 0"
else
  fail "backend dry-run exits 0"
  sed -n '1,80p' "$LOG_DRY" >&2
fi
check "backend dry-run creates no release" test ! -e "$RELEASES/9.9.9-$TS"
check_log "backend dry-run reports plan" "dry-run: release=" "$LOG_DRY"

PORT="$(free_port)"
LOG_APPLY="$WORK/backend-apply.log"
if env HS_RELEASES_ROOT="$RELEASES" HS_STAGE_PORT="$PORT" HS_STAGE_TMP_ROOT="$STAGE_TMP" \
  HS_ALLOW_NONROOT=1 HS_SERVICE_USER="$(id -un)" HS_SERVICE_GROUP="$(id -gn)" \
  bash "$REL/prepare-backend.sh" --apply 9.9.9 "$TS" "$FX_UPLOAD" "$FX_VENV" >"$LOG_APPLY" 2>&1; then
  pass "backend apply exits 0"
else
  fail "backend apply exits 0"
  sed -n '1,120p' "$LOG_APPLY" >&2
fi
RELEASE="$RELEASES/9.9.9-$TS"
check "backend extracted app/main.py" test -f "$RELEASE/backend/app/main.py"
check "backend extracted seeds" test -f "$RELEASE/data/seeds/sample.json"
check "backend links existing venv" test -L "$RELEASE/.venv"
check "backend venv target preserved" test "$(readlink "$RELEASE/.venv")" = "$FX_VENV"
check "backend wrote PREPARED.txt" test -f "$RELEASE/PREPARED.txt"
check "backend release dir mode 750" test "$(stat -c '%a' "$RELEASE")" = "750"
check "backend file mode 640" test "$(stat -c '%a' "$RELEASE/backend/app/main.py")" = "640"
check_log "backend staging health passed" "health=ok" "$LOG_APPLY"
check_log "backend staging openapi version passed" "openapi_version=9.9.9" "$LOG_APPLY"
check_log "backend staging used isolated env" "env_isolation=env -i allowlist" "$LOG_APPLY"
check_log "backend staging stopped temp process" "temp_process=stopped" "$LOG_APPLY"
if port_open "$PORT"; then
  fail "backend staging temp port closed"
else
  pass "backend staging temp port closed"
fi
check "backend staging removed temp dirs" test -z "$(find "$STAGE_TMP" -mindepth 1 -maxdepth 1 -print -quit)"

LOG_OVERWRITE="$WORK/backend-overwrite.log"
if env HS_RELEASES_ROOT="$RELEASES" HS_STAGE_PORT=auto HS_STAGE_TMP_ROOT="$STAGE_TMP" \
  HS_ALLOW_NONROOT=1 HS_SERVICE_USER="$(id -un)" HS_SERVICE_GROUP="$(id -gn)" \
  bash "$REL/prepare-backend.sh" --apply 9.9.9 "$TS" "$FX_UPLOAD" "$FX_VENV" >"$LOG_OVERWRITE" 2>&1; then
  fail "backend refuses to overwrite existing release"
else
  pass "backend refuses to overwrite existing release"
fi
check_log "backend overwrite refusal explains why" "already exists" "$LOG_OVERWRITE"
check "backend existing release untouched" test -f "$RELEASE/backend/app/main.py"

make_fixture 9.9.8 "$TS" "$WORK/fx998"
mkdir -p "$WORK/releases998"
printf 'corrupt\n' >> "$FX_UPLOAD/data-seeds-9.9.8.tar.gz"
LOG_HASH="$WORK/backend-hash.log"
if env HS_RELEASES_ROOT="$WORK/releases998" \
  bash "$REL/prepare-backend.sh" 9.9.8 "$TS" "$FX_UPLOAD" "$FX_VENV" >"$LOG_HASH" 2>&1; then
  fail "backend rejects package hash mismatch"
else
  pass "backend rejects package hash mismatch"
fi
check_log "backend hash failure is explicit" "checksum verification failed" "$LOG_HASH"
check "backend hash failure creates nothing" test ! -e "$WORK/releases998/9.9.8-$TS"

make_fixture 9.9.7 "$TS" "$WORK/fx997"
mkdir -p "$WORK/releases997"
sed -i 's/^version=9.9.7$/version=9.9.6/' "$FX_UPLOAD/SOURCE.txt"
LOG_SOURCE="$WORK/backend-source.log"
if env HS_RELEASES_ROOT="$WORK/releases997" \
  bash "$REL/prepare-backend.sh" 9.9.7 "$TS" "$FX_UPLOAD" "$FX_VENV" >"$LOG_SOURCE" 2>&1; then
  fail "backend rejects SOURCE version mismatch"
else
  pass "backend rejects SOURCE version mismatch"
fi
check_log "backend SOURCE mismatch is explicit" "SOURCE.txt version" "$LOG_SOURCE"

make_fixture 9.9.5 "$TS" "$WORK/fx995"
FE="$WORK/fe995"
PREV="$WORK/prev995/dist"
mkdir -p "$FE" "$PREV"
printf 'old\n' > "$PREV/index.html"
printf 'old\n' > "$PREV/sw.js"
LOG_FE_DRY="$WORK/frontend-dry.log"
if env HS_FE_ROOT="$FE" HS_STAGING_ROOT="$FE/staging" HS_PREPARED_ROOT="$FE/prepared" \
  bash "$REL/prepare-frontend.sh" 9.9.5 "$TS" "$FX_UPLOAD" "$PREV" >"$LOG_FE_DRY" 2>&1; then
  pass "frontend dry-run exits 0"
else
  fail "frontend dry-run exits 0"
  sed -n '1,80p' "$LOG_FE_DRY" >&2
fi
check "frontend dry-run creates no staging" test ! -e "$FE/staging/9.9.5-$TS"
check "frontend dry-run creates no prepared" test ! -e "$FE/prepared/9.9.5-$TS"
check_log "frontend dry-run reports dynamic manifest" "manifest_entries=" "$LOG_FE_DRY"

LOG_FE_APPLY="$WORK/frontend-apply.log"
if env HS_FE_ROOT="$FE" HS_STAGING_ROOT="$FE/staging" HS_PREPARED_ROOT="$FE/prepared" \
  HS_ALLOW_NONROOT=1 bash "$REL/prepare-frontend.sh" --apply 9.9.5 "$TS" "$FX_UPLOAD" "$PREV" >"$LOG_FE_APPLY" 2>&1; then
  pass "frontend apply exits 0"
else
  fail "frontend apply exits 0"
  sed -n '1,120p' "$LOG_FE_APPLY" >&2
fi
FE_STAGE="$FE/staging/9.9.5-$TS"
FE_READY="$FE/prepared/9.9.5-$TS"
check "frontend staged index.html" test -f "$FE_STAGE/dist/index.html"
check "frontend prepared sw.js" test -f "$FE_READY/dist/sw.js"
check "frontend wrote PREPARED.txt" test -f "$FE_READY/PREPARED.txt"
check "frontend prepared manifest verifies" bash -c "cd '$FE_READY/dist' && sha256sum -c '$FX_UPLOAD/dist-files.SHA256SUMS' --quiet"
manifest_entries="$(wc -l < "$FX_UPLOAD/dist-files.SHA256SUMS" | tr -d '[:space:]')"
check "frontend prepared file count matches manifest" test "$(find "$FE_READY/dist" -type f | wc -l | tr -d '[:space:]')" = "$manifest_entries"
check_log "frontend apply reports both verifications" "manifest verified on staging and prepared" "$LOG_FE_APPLY"

LOG_FE_OVERWRITE="$WORK/frontend-overwrite.log"
if env HS_FE_ROOT="$FE" HS_STAGING_ROOT="$FE/staging" HS_PREPARED_ROOT="$FE/prepared" \
  HS_ALLOW_NONROOT=1 bash "$REL/prepare-frontend.sh" --apply 9.9.5 "$TS" "$FX_UPLOAD" "$PREV" >"$LOG_FE_OVERWRITE" 2>&1; then
  fail "frontend refuses to overwrite existing release"
else
  pass "frontend refuses to overwrite existing release"
fi
check_log "frontend overwrite refusal explains why" "already exists" "$LOG_FE_OVERWRITE"

make_fixture 9.9.4 "$TS" "$WORK/fx994"
FE2="$WORK/fe994"
PREV2="$WORK/prev994/dist"
mkdir -p "$FE2" "$PREV2"
printf 'old\n' > "$PREV2/index.html"
printf 'old\n' > "$PREV2/sw.js"
sed -i '2s/^[0-9a-f]\{64\}/0000000000000000000000000000000000000000000000000000000000000000/' "$FX_UPLOAD/dist-files.SHA256SUMS"
LOG_FE_TAMPER="$WORK/frontend-tamper.log"
if env HS_FE_ROOT="$FE2" HS_STAGING_ROOT="$FE2/staging" HS_PREPARED_ROOT="$FE2/prepared" \
  HS_ALLOW_NONROOT=1 bash "$REL/prepare-frontend.sh" --apply 9.9.4 "$TS" "$FX_UPLOAD" "$PREV2" >"$LOG_FE_TAMPER" 2>&1; then
  fail "frontend rejects tampered manifest hash"
else
  pass "frontend rejects tampered manifest hash"
fi
check_log "frontend tamper failure is explicit" "checksum verification failed" "$LOG_FE_TAMPER"
check "frontend tamper removes staging" test ! -e "$FE2/staging/9.9.4-$TS"
check "frontend tamper removes prepared" test ! -e "$FE2/prepared/9.9.4-$TS"

make_fixture 9.9.3 "$TS" "$WORK/fx993"
FE3="$WORK/fe993"
PREV3="$WORK/prev993/dist"
mkdir -p "$FE3" "$PREV3"
printf 'old\n' > "$PREV3/index.html"
printf 'old\n' > "$PREV3/sw.js"
sed -i 's/^dist_files=.*/dist_files=999/' "$FX_UPLOAD/PACKAGE.txt"
LOG_FE_COUNT="$WORK/frontend-count.log"
if env HS_FE_ROOT="$FE3" HS_STAGING_ROOT="$FE3/staging" HS_PREPARED_ROOT="$FE3/prepared" \
  bash "$REL/prepare-frontend.sh" 9.9.3 "$TS" "$FX_UPLOAD" "$PREV3" >"$LOG_FE_COUNT" 2>&1; then
  fail "frontend rejects PACKAGE dist_files mismatch"
else
  pass "frontend rejects PACKAGE dist_files mismatch"
fi
check_log "frontend count mismatch is explicit" "dist_files 999" "$LOG_FE_COUNT"

make_package_fixture 9.9.2 "$WORK/pkg992"
LOG_PKG="$WORK/package.log"
if bash "$REL/package.sh" --ts "$TS" --version 9.9.2 --root "$PKG_ROOT" --out "$PKG_OUT" >"$LOG_PKG" 2>&1; then
  pass "package exits 0"
else
  fail "package exits 0"
  sed -n '1,120p' "$LOG_PKG" >&2
fi
PKG_SEEDS_TAR="$PKG_OUT/data-seeds-9.9.2.tar.gz"
PKG_SEEDS_LIST="$PKG_SEEDS_TAR.list"
check "package wrote seeds archive" test -s "$PKG_SEEDS_TAR"
check "package wrote seeds file list" test -s "$PKG_SEEDS_LIST"
check "package fixture keeps audit source on disk" test -f "$PKG_ROOT/data/seeds/math/gaokao/questions_20261123.jsonl"
check_absent "package excludes audit-only gaokao source from list" "seeds/math/gaokao/questions_20261123.jsonl" "$PKG_SEEDS_LIST"
check "package excludes audit-only gaokao source from archive" bash -c "! tar -tzf '$PKG_SEEDS_TAR' | grep -Fxq 'seeds/math/gaokao/questions_20261123.jsonl'"
check "package includes gaokao release dataset" grep -Fxq "seeds/math/gaokao/release/questions_20261123_release.jsonl" "$PKG_SEEDS_LIST"
check "package keeps gaokao attribution" grep -Fxq "seeds/math/gaokao/ATTRIBUTION.md" "$PKG_SEEDS_LIST"
check "package keeps gaokao manifest" grep -Fxq "seeds/math/gaokao/manifest.json" "$PKG_SEEDS_LIST"
check "package keeps gaokao release manifest" grep -Fxq "seeds/math/gaokao/release/manifest.release.json" "$PKG_SEEDS_LIST"
check "package keeps unrelated seeds" grep -Fxq "seeds/sample.json" "$PKG_SEEDS_LIST"
check "package verifies its own archives" bash -c "cd '$PKG_OUT' && sha256sum -c SHA256SUMS --quiet"

printf '\n%s passed, %s failed\n' "$PASS" "$FAIL"
if [ "$FAIL" -eq 0 ]; then
  exit 0
fi
exit 1
