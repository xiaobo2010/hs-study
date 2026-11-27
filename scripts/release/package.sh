#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TS="${TS:-}"
VERSION="${VERSION:-}"
ROOT="${ROOT:-$(cd "$SCRIPT_DIR/../.." && pwd)}"
OUT="${OUT:-}"
DRY=0

log() { printf '[package] %s\n' "$*"; }
die() { printf '[package] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
usage: package.sh --ts <timestamp> [--version <x.y.z>] [--root <repo>] [--out <dir>] [--dry-run]
env:   TS VERSION ROOT OUT PACKAGE_ROOT
notes: --ts is required (YYYYMMDD-HHMMSS); --version defaults to the version field
       in <root>/package.json; --out defaults to ${PACKAGE_ROOT:-/tmp/opencode}/hs-release-<version>-<ts>
USAGE
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --ts) [ "$#" -ge 2 ] || die "--ts requires a value"; TS="$2"; shift 2 ;;
    --version) [ "$#" -ge 2 ] || die "--version requires a value"; VERSION="$2"; shift 2 ;;
    --root) [ "$#" -ge 2 ] || die "--root requires a value"; ROOT="$2"; shift 2 ;;
    --out) [ "$#" -ge 2 ] || die "--out requires a value"; OUT="$2"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

[ -n "$TS" ] || { usage >&2; die "--ts is required"; }
[[ "$TS" =~ ^[0-9]{8}-[0-9]{6}$ ]] || die "invalid ts '$TS' (want YYYYMMDD-HHMMSS)"
[ -d "$ROOT" ] || die "root not found: $ROOT"
ROOT="$(cd "$ROOT" && pwd)"

if [ -z "$VERSION" ]; then
  [ -f "$ROOT/package.json" ] || die "missing $ROOT/package.json (pass --version explicitly)"
  command -v python3 >/dev/null || die "python3 required to read package.json"
  VERSION="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["version"])' "$ROOT/package.json")" \
    || die "cannot read version from $ROOT/package.json"
fi
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "invalid version '$VERSION'"

[ -d "$ROOT/backend" ] || die "missing backend dir under $ROOT"
[ -d "$ROOT/data/seeds" ] || die "missing data/seeds under $ROOT"
[ -f "$ROOT/dist/index.html" ] || die "missing dist/index.html under $ROOT"
[ -f "$ROOT/dist/sw.js" ] || die "missing dist/sw.js under $ROOT"

OUT="${OUT:-${PACKAGE_ROOT:-/tmp/opencode}/hs-release-$VERSION-$TS}"
[ -e "$OUT" ] && die "output dir already exists: $OUT (use a new --ts or remove it)"

for c in git tar sha256sum; do
  command -v "$c" >/dev/null || die "missing required command: $c"
done

git -C "$ROOT" rev-parse HEAD >/dev/null 2>&1 || die "$ROOT is not a git work tree"

BACKEND_TAR="backend-$VERSION-source.tar.gz"
SEEDS_TAR="data-seeds-$VERSION.tar.gz"
FRONTEND_TAR="frontend-$VERSION-dist.tar.gz"
AUDIT_ONLY_SEED="seeds/math/gaokao/questions_20261123.jsonl"
RELEASE_SEED="seeds/math/gaokao/release/questions_20261123_release.jsonl"

if [ "$DRY" = 1 ]; then
  log "dry-run: would write $OUT"
  log "dry-run: version=$VERSION ts=$TS root=$ROOT head=$(git -C "$ROOT" rev-parse --short HEAD)"
  log "dry-run: backend=$BACKEND_TAR seeds=$SEEDS_TAR frontend=$FRONTEND_TAR"
  log "dry-run: excluded_seed=$AUDIT_ONLY_SEED"
  log "dry-run: dist_files=$(find "$ROOT/dist" -type f | wc -l) seed_files=$(find "$ROOT/data/seeds" -type f | wc -l)"
  exit 0
fi

umask 077
mkdir -p "$OUT"

log "source identity"
{
  echo "package=hs-study"
  echo "version=$VERSION"
  echo "ts=$TS"
  echo "git_head=$(git -C "$ROOT" rev-parse HEAD)"
  echo "git_branch=$(git -C "$ROOT" rev-parse --abbrev-ref HEAD)"
  echo "dirty_files=$(git -C "$ROOT" status --porcelain=v1 | wc -l)"
  echo "status_hash=$(git -C "$ROOT" status --porcelain=v1 | sha256sum | cut -d' ' -f1)"
  echo "worktree_diff_hash=$(git -C "$ROOT" diff HEAD | sha256sum | cut -d' ' -f1)"
  echo "packaged_at=$(date -Iseconds)"
} > "$OUT/SOURCE.txt"

log "backend package"
tar -C "$ROOT/backend" \
  --exclude='.venv' --exclude='venv' --exclude='__pycache__' --exclude='*.pyc' \
  --exclude='.env' --exclude='.env.*' --exclude='*.db' --exclude='*.sqlite*' \
  --exclude='data' --exclude='.pytest_cache' --exclude='.mypy_cache' --exclude='.ruff_cache' \
  --exclude='*.log' --exclude='.coverage' --exclude='htmlcov' \
  --exclude='credentials' --exclude='secrets' --exclude='*.pem' --exclude='*.key' --exclude='*.p12' \
  -czf "$OUT/$BACKEND_TAR" .
tar -tzf "$OUT/$BACKEND_TAR" > "$OUT/$BACKEND_TAR.list"

for f in ./app/main.py ./pyproject.toml ./alembic.ini; do
  grep -Fxq "$f" "$OUT/$BACKEND_TAR.list" || die "missing $f in $BACKEND_TAR"
done
grep -Eq '^\./alembic/versions/[^/]+\.py$' "$OUT/$BACKEND_TAR.list" || die "no alembic revision in $BACKEND_TAR"

log "data seeds package"
tar -C "$ROOT/data" --exclude="$AUDIT_ONLY_SEED" -czf "$OUT/$SEEDS_TAR" seeds
tar -tzf "$OUT/$SEEDS_TAR" > "$OUT/$SEEDS_TAR.list"
if [ -e "$ROOT/data/$AUDIT_ONLY_SEED" ]; then
  if grep -Fxq "$AUDIT_ONLY_SEED" "$OUT/$SEEDS_TAR.list"; then
    die "audit-only seed file was packaged: $AUDIT_ONLY_SEED"
  fi
  grep -Fxq "$RELEASE_SEED" "$OUT/$SEEDS_TAR.list" || die "missing release seed file: $RELEASE_SEED"
fi
seed_files=$(find "$ROOT/data/seeds" -type f | wc -l)
[ "$seed_files" -gt 0 ] || die "data/seeds has no files"

log "frontend dist package"
tar -C "$ROOT/dist" -czf "$OUT/$FRONTEND_TAR" .
tar -tzf "$OUT/$FRONTEND_TAR" > "$OUT/$FRONTEND_TAR.list"
for f in ./index.html ./sw.js; do
  grep -Fxq "$f" "$OUT/$FRONTEND_TAR.list" || die "missing $f in $FRONTEND_TAR"
done

scan_forbidden() {
  local list="$1" archive="$2"
  if grep -Eq '(^|/)(\.env(\.[^/]*)?|\.venv|venv|node_modules|credentials|secrets)(/|$)|\.(db|sqlite|sqlite3|pem|key|p12|pfx)$' "$list"; then
    grep -E '(^|/)(\.env(\.[^/]*)?|\.venv|venv|node_modules|credentials|secrets)(/|$)|\.(db|sqlite|sqlite3|pem|key|p12|pfx)$' "$list" | head -20 >&2
    die "forbidden path inside $archive"
  fi
}
scan_forbidden "$OUT/$BACKEND_TAR.list" "$BACKEND_TAR"
scan_forbidden "$OUT/$FRONTEND_TAR.list" "$FRONTEND_TAR"

log "hashes"
(
  cd "$OUT"
  sha256sum "$BACKEND_TAR" "$SEEDS_TAR" "$FRONTEND_TAR"
) > "$OUT/SHA256SUMS"

(
  cd "$ROOT/dist"
  find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum
) > "$OUT/dist-files.SHA256SUMS"

{
  echo "dist_files=$(wc -l < "$OUT/dist-files.SHA256SUMS")"
  echo "seed_files=$seed_files"
  echo "index_html_sha256=$(sha256sum "$ROOT/dist/index.html" | cut -d' ' -f1)"
  echo "sw_sha256=$(sha256sum "$ROOT/dist/sw.js" | cut -d' ' -f1)"
} > "$OUT/PACKAGE.txt"

log "verify"
(
  cd "$OUT"
  sha256sum -c SHA256SUMS --quiet
)
(
  cd "$ROOT/dist"
  sha256sum -c "$OUT/dist-files.SHA256SUMS" --quiet
)
tar -tzf "$OUT/$BACKEND_TAR" >/dev/null
tar -tzf "$OUT/$SEEDS_TAR" >/dev/null
tar -tzf "$OUT/$FRONTEND_TAR" >/dev/null
log "verify=OK"

log "out=$OUT"
cat "$OUT/PACKAGE.txt"
du -sh "$OUT"
