#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

APPLY=0
FE_ROOT="${HS_FE_ROOT:-/www/study}"
STAGING_ROOT="${HS_STAGING_ROOT:-$FE_ROOT/staging}"
PREPARED_ROOT="${HS_PREPARED_ROOT:-$FE_ROOT/prepared}"
ALLOW_NONROOT="${HS_ALLOW_NONROOT:-0}"
VERSION=""
TS=""
UPLOAD=""
PREV=""
STAGE=""
READY=""
TMP=""
CREATED_STAGE=0
CREATED_READY=0

log() { printf '[prepare-frontend] %s\n' "$*"; }
die() { printf '[prepare-frontend] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
usage: prepare-frontend.sh [--dry-run|--apply] <version> <ts> <upload-dir> <previous-dist>
env:   HS_FE_ROOT HS_STAGING_ROOT HS_PREPARED_ROOT HS_ALLOW_NONROOT
notes: default is dry-run; --apply extracts the verified frontend package into
       $HS_STAGING_ROOT/<version>-<ts>/dist, verifies every manifest entry, copies it to
       $HS_PREPARED_ROOT/<version>-<ts>/dist and verifies again. It never changes nginx
       or activates a release.
USAGE
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --apply) APPLY=1; shift ;;
    --dry-run) APPLY=0; shift ;;
    -h|--help) usage; exit 0 ;;
    -*) die "unknown flag: $1" ;;
    *) break ;;
  esac
done

[ "$#" -eq 4 ] || { usage >&2; die "expected 4 arguments, got $#"; }
VERSION="$1"
TS="$2"
UPLOAD="${3%/}"
PREV="${4%/}"

[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "invalid version '$VERSION'"
[[ "$TS" =~ ^[0-9]{8}-[0-9]{6}$ ]] || die "invalid ts '$TS' (want YYYYMMDD-HHMMSS)"
[[ "$UPLOAD" = /* ]] || die "upload dir must be an absolute path"
[[ "$PREV" = /* ]] || die "previous dist must be an absolute path"
[[ "$FE_ROOT" = /* ]] || die "HS_FE_ROOT must be an absolute path"
[[ "$STAGING_ROOT" = /* ]] || die "HS_STAGING_ROOT must be an absolute path"
[[ "$PREPARED_ROOT" = /* ]] || die "HS_PREPARED_ROOT must be an absolute path"

STAGING_ROOT="${STAGING_ROOT%/}"
PREPARED_ROOT="${PREPARED_ROOT%/}"
STAGE="$STAGING_ROOT/$VERSION-$TS"
READY="$PREPARED_ROOT/$VERSION-$TS"

[ -d "$FE_ROOT" ] || die "frontend root missing: $FE_ROOT"
[ -d "$UPLOAD" ] || die "upload dir missing: $UPLOAD"
[ -d "$PREV" ] || die "previous dist missing: $PREV"
[ -f "$PREV/index.html" ] || die "previous dist has no index.html: $PREV"
[ -f "$PREV/sw.js" ] || log "WARN: previous dist has no sw.js: $PREV"
[ ! -e "$STAGE" ] || die "staging release already exists: $STAGE (refusing to overwrite)"
[ ! -e "$READY" ] || die "prepared release already exists: $READY (refusing to overwrite)"
[ "$PREV" != "$READY/dist" ] || die "previous dist equals target dist: $PREV"

FRONTEND_ARCHIVE="frontend-$VERSION-dist.tar.gz"
MANIFEST="$UPLOAD/dist-files.SHA256SUMS"

need() { command -v "$1" >/dev/null || die "missing required command: $1"; }
for c in tar sha256sum sed grep find install awk diff sort mktemp tr wc; do need "$c"; done

source_value() { sed -n "s/^$1=//p" "$UPLOAD/SOURCE.txt" | tail -1; }

[ -f "$UPLOAD/SOURCE.txt" ] || die "missing $UPLOAD/SOURCE.txt"
[ -f "$UPLOAD/PACKAGE.txt" ] || die "missing $UPLOAD/PACKAGE.txt"
[ -f "$UPLOAD/SHA256SUMS" ] || die "missing $UPLOAD/SHA256SUMS"
[ -f "$UPLOAD/$FRONTEND_ARCHIVE" ] || die "missing $UPLOAD/$FRONTEND_ARCHIVE"
[ -f "$MANIFEST" ] || die "missing $MANIFEST"

[ "$(source_value package)" = "hs-study" ] || die "SOURCE.txt package is not hs-study"
[ "$(source_value version)" = "$VERSION" ] || die "SOURCE.txt version '$(source_value version)' != $VERSION"
[ "$(source_value ts)" = "$TS" ] || die "SOURCE.txt ts '$(source_value ts)' != $TS"

grep -Fq "  $FRONTEND_ARCHIVE" "$UPLOAD/SHA256SUMS" || die "$FRONTEND_ARCHIVE is not listed in SHA256SUMS"
( cd "$UPLOAD" && sha256sum -c SHA256SUMS --quiet ) || die "package checksum verification failed in $UPLOAD"

check_archive_safety() {
  local archive="$1"
  tar -tzf "$archive" >/dev/null || die "unreadable archive: $archive"
  if tar -tzf "$archive" | grep -E '(^/|(^|/)\.\.(/|$))' >/dev/null; then
    die "unsafe absolute or parent path inside $archive"
  fi
  if tar -tzf "$archive" | grep -E '(^|/)(\.env(\.[^/]*)?|\.venv|venv|node_modules|credentials|secrets)(/|$)|\.(db|sqlite|sqlite3|pem|key|p12|pfx)$' >/dev/null; then
    die "forbidden credential, database or environment path inside $archive"
  fi
}
check_archive_safety "$UPLOAD/$FRONTEND_ARCHIVE"

tar_has() { tar -tzf "$1" | grep -Fx "$2" >/dev/null; }
tar_has "$UPLOAD/$FRONTEND_ARCHIVE" "./index.html" || die "frontend archive lacks ./index.html"
tar_has "$UPLOAD/$FRONTEND_ARCHIVE" "./sw.js" || die "frontend archive lacks ./sw.js"

manifest_count="$(wc -l < "$MANIFEST" | tr -d '[:space:]')"
[ "$manifest_count" -gt 0 ] || die "empty frontend manifest: $MANIFEST"
grep -Fq "  ./index.html" "$MANIFEST" || die "manifest lacks ./index.html"
grep -Fq "  ./sw.js" "$MANIFEST" || die "manifest lacks ./sw.js"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/hs-prepare-frontend-XXXXXX")"
cleanup() {
  local rc=$?
  set +e
  trap - EXIT INT TERM
  if [ "$rc" -ne 0 ]; then
    if [ "$CREATED_READY" = 1 ] && [ "$READY" = "$PREPARED_ROOT/$VERSION-$TS" ] && [ -d "$READY" ] && [ ! -L "$READY" ]; then
      rm -rf -- "$READY"
      log "removed incomplete prepared release: $READY"
    fi
    if [ "$CREATED_STAGE" = 1 ] && [ "$STAGE" = "$STAGING_ROOT/$VERSION-$TS" ] && [ -d "$STAGE" ] && [ ! -L "$STAGE" ]; then
      rm -rf -- "$STAGE"
      log "removed incomplete staging release: $STAGE"
    fi
  fi
  if [ -n "$TMP" ] && [ -d "$TMP" ]; then
    rm -rf -- "$TMP"
  fi
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

sed -n 's/^[0-9a-f]\{64\}  //p' "$MANIFEST" | LC_ALL=C sort > "$TMP/manifest.names"
tar -tzf "$UPLOAD/$FRONTEND_ARCHIVE" | grep -v '/$' | LC_ALL=C sort > "$TMP/archive.names"
diff -u "$TMP/manifest.names" "$TMP/archive.names" >&2 || die "frontend archive entries do not match $MANIFEST"

tar_file_count="$(wc -l < "$TMP/archive.names" | tr -d '[:space:]')"
[ "$tar_file_count" = "$manifest_count" ] || die "archive files $tar_file_count != manifest entries $manifest_count"

package_dist_files="$(sed -n 's/^dist_files=//p' "$UPLOAD/PACKAGE.txt" | tail -1 | tr -d '[:space:]')"
[ -n "$package_dist_files" ] || die "PACKAGE.txt has no dist_files"
[ "$package_dist_files" = "$manifest_count" ] || die "PACKAGE.txt dist_files $package_dist_files != manifest entries $manifest_count"

manifest_hash() { awk -v p="$1" '$2 == p { print $1 }' "$MANIFEST" | tail -1; }
index_hash="$(manifest_hash ./index.html)"
sw_hash="$(manifest_hash ./sw.js)"
[ -n "$index_hash" ] || die "manifest has no hash for ./index.html"
[ -n "$sw_hash" ] || die "manifest has no hash for ./sw.js"
[ "$(sed -n 's/^index_html_sha256=//p' "$UPLOAD/PACKAGE.txt" | tail -1)" = "$index_hash" ] || die "PACKAGE.txt index hash != manifest"
[ "$(sed -n 's/^sw_sha256=//p' "$UPLOAD/PACKAGE.txt" | tail -1)" = "$sw_hash" ] || die "PACKAGE.txt sw hash != manifest"

if [ "$APPLY" != 1 ]; then
  log "dry-run: version=$VERSION ts=$TS"
  log "dry-run: upload=$UPLOAD"
  log "dry-run: staging=$STAGE (must not exist)"
  log "dry-run: prepared=$READY (must not exist)"
  log "dry-run: previous=$PREV"
  log "dry-run: package checksums=OK manifest_entries=$manifest_count"
  log "dry-run: archive entries match manifest; index_html_sha256=$index_hash"
  log "dry-run: would extract to staging/dist (0755/0644), verify all $manifest_count entries, copy to prepared/dist, verify again"
  log "dry-run: no nginx config, certificate or active production path is touched"
  exit 0
fi

if [ "$(id -u)" -eq 0 ]; then
  :
elif [ "$ALLOW_NONROOT" = "1" ]; then
  log "WARN: HS_ALLOW_NONROOT=1 set; fixture/test mode without root ownership checks"
else
  die "must run as root"
fi

[ ! -e "$STAGE" ] || die "staging release appeared while preparing: $STAGE (refusing to overwrite)"
[ ! -e "$READY" ] || die "prepared release appeared while preparing: $READY (refusing to overwrite)"
[ "$STAGE" = "$STAGING_ROOT/$VERSION-$TS" ] || die "unexpected staging path: $STAGE"
[ "$READY" = "$PREPARED_ROOT/$VERSION-$TS" ] || die "unexpected prepared path: $READY"

install -d -m 0755 "$STAGING_ROOT" "$PREPARED_ROOT"
CREATED_STAGE=1
install -d -m 0755 "$STAGE" "$STAGE/dist"

log "extracting frontend to staging"
tar -xzf "$UPLOAD/$FRONTEND_ARCHIVE" -C "$STAGE/dist"
find "$STAGE" -type d -exec chmod 0755 {} +
find "$STAGE" -type f -exec chmod 0644 {} +

( cd "$STAGE/dist" && sha256sum -c "$MANIFEST" --quiet ) || die "staging dist checksum verification failed"
stage_files="$(find "$STAGE/dist" -type f | wc -l | tr -d '[:space:]')"
[ "$stage_files" = "$manifest_count" ] || die "staging dist files $stage_files != manifest entries $manifest_count"
log "staging verified: $stage_files entries"

CREATED_READY=1
cp -a "$STAGE" "$READY"
install -m 0644 "$UPLOAD/SOURCE.txt" "$UPLOAD/PACKAGE.txt" "$READY/"
( cd "$READY/dist" && sha256sum -c "$MANIFEST" --quiet ) || die "prepared dist checksum verification failed"
ready_files="$(find "$READY/dist" -type f | wc -l | tr -d '[:space:]')"
[ "$ready_files" = "$manifest_count" ] || die "prepared dist files $ready_files != manifest entries $manifest_count"

{
  echo "state=prepared"
  echo "kind=frontend"
  echo "version=$VERSION"
  echo "ts=$TS"
  echo "upload=$UPLOAD"
  echo "prepared=$READY"
  echo "dist=$READY/dist"
  echo "previous_dist=$PREV"
  echo "dist_files=$ready_files"
  echo "index_html_sha256=$index_hash"
  echo "sw_sha256=$sw_hash"
  echo "source_git_head=$(source_value git_head)"
  echo "prepared_at=$(date -Iseconds)"
} > "$READY/PREPARED.txt"
chmod 0644 "$READY/PREPARED.txt"

if [ "$(id -u)" -eq 0 ]; then
  chown -R root:root "$STAGE" "$READY"
  find "$STAGE" "$READY" -type d -exec chmod 0755 {} +
  find "$STAGE" "$READY" -type f -exec chmod 0644 {} +
fi

log "staging prepared: $STAGE/dist ($stage_files files)"
log "prepared release: $READY/dist ($ready_files files)"
log "manifest verified on staging and prepared"
log "PASS prepare-frontend $VERSION $TS"
log "next: activate-frontend.sh --dry-run --manifest $MANIFEST $VERSION $TS $READY/dist $PREV"
