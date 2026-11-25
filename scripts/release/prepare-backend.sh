#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

APPLY=0
RELEASES_ROOT="${HS_RELEASES_ROOT:-/opt/hs-study/releases}"
SERVICE_USER="${HS_SERVICE_USER:-hs-study}"
SERVICE_GROUP="${HS_SERVICE_GROUP:-hs-study}"
STAGING_SCRIPT="${HS_STAGING_SCRIPT:-$SCRIPT_DIR/staging-backend.sh}"
STAGE_PORT="${HS_STAGE_PORT:-8339}"
ALLOW_NONROOT="${HS_ALLOW_NONROOT:-0}"
SKIP_STAGING="${HS_SKIP_STAGING:-0}"
VERSION=""
TS=""
UPLOAD=""
VENV=""
RELEASE=""
CREATED=0

log() { printf '[prepare-backend] %s\n' "$*"; }
die() { printf '[prepare-backend] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
usage: prepare-backend.sh [--dry-run|--apply] <version> <ts> <upload-dir> <existing-venv-dir>
env:   HS_RELEASES_ROOT HS_SERVICE_USER HS_SERVICE_GROUP HS_STAGING_SCRIPT HS_STAGE_PORT
       HS_SKIP_STAGING HS_ALLOW_NONROOT
notes: default is dry-run; --apply extracts the verified backend + seeds package into
       $HS_RELEASES_ROOT/<version>-<ts>, links the existing venv read-only and runs
       staging-backend.sh. It never installs dependencies, migrates, imports seeds or
       touches the active production service.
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
VENV="${4%/}"

[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "invalid version '$VERSION'"
[[ "$TS" =~ ^[0-9]{8}-[0-9]{6}$ ]] || die "invalid ts '$TS' (want YYYYMMDD-HHMMSS)"
[[ "$UPLOAD" = /* ]] || die "upload dir must be an absolute path"
[[ "$VENV" = /* ]] || die "existing venv must be an absolute path"
[[ "$RELEASES_ROOT" = /* ]] || die "HS_RELEASES_ROOT must be an absolute path"
[[ "$STAGE_PORT" =~ ^([0-9]+|auto)$ ]] || die "invalid HS_STAGE_PORT '$STAGE_PORT'"

RELEASES_ROOT="${RELEASES_ROOT%/}"
RELEASE="$RELEASES_ROOT/$VERSION-$TS"

[ -d "$UPLOAD" ] || die "upload dir missing: $UPLOAD"
[ -d "$(dirname "$RELEASE")" ] || die "releases root missing: $(dirname "$RELEASE")"
[ ! -e "$RELEASE" ] || die "release already exists: $RELEASE (refusing to overwrite)"
[ ! -L "$RELEASE" ] || die "release path is a symlink: $RELEASE"

BACKEND_ARCHIVE="backend-$VERSION-source.tar.gz"
SEEDS_ARCHIVE="data-seeds-$VERSION.tar.gz"

need() { command -v "$1" >/dev/null || die "missing required command: $1"; }
for c in tar sha256sum sed grep find install readlink; do need "$c"; done

source_value() { sed -n "s/^$1=//p" "$UPLOAD/SOURCE.txt" | tail -1; }

[ -f "$UPLOAD/SOURCE.txt" ] || die "missing $UPLOAD/SOURCE.txt"
[ -f "$UPLOAD/PACKAGE.txt" ] || die "missing $UPLOAD/PACKAGE.txt"
[ -f "$UPLOAD/SHA256SUMS" ] || die "missing $UPLOAD/SHA256SUMS"
[ -f "$UPLOAD/$BACKEND_ARCHIVE" ] || die "missing $UPLOAD/$BACKEND_ARCHIVE"
[ -f "$UPLOAD/$SEEDS_ARCHIVE" ] || die "missing $UPLOAD/$SEEDS_ARCHIVE"

[ "$(source_value package)" = "hs-study" ] || die "SOURCE.txt package is not hs-study"
[ "$(source_value version)" = "$VERSION" ] || die "SOURCE.txt version '$(source_value version)' != $VERSION"
[ "$(source_value ts)" = "$TS" ] || die "SOURCE.txt ts '$(source_value ts)' != $TS"

for archive in "$BACKEND_ARCHIVE" "$SEEDS_ARCHIVE"; do
  grep -Fq "  $archive" "$UPLOAD/SHA256SUMS" || die "$archive is not listed in SHA256SUMS"
done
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

check_archive_safety "$UPLOAD/$BACKEND_ARCHIVE"
check_archive_safety "$UPLOAD/$SEEDS_ARCHIVE"

tar_has() { tar -tzf "$1" | grep -Fx "$2" >/dev/null; }
tar_has "$UPLOAD/$BACKEND_ARCHIVE" "./app/main.py" || die "backend archive lacks ./app/main.py"
tar_has "$UPLOAD/$BACKEND_ARCHIVE" "./pyproject.toml" || die "backend archive lacks ./pyproject.toml"
tar_has "$UPLOAD/$BACKEND_ARCHIVE" "./alembic.ini" || die "backend archive lacks ./alembic.ini"
if ! tar -tzf "$UPLOAD/$BACKEND_ARCHIVE" | grep -E '^\./alembic/versions/[^/]+\.py$' >/dev/null; then
  die "backend archive has no alembic revision"
fi
if ! tar -tzf "$UPLOAD/$SEEDS_ARCHIVE" | grep -E '^seeds/[^/]+' >/dev/null; then
  die "seeds archive has no seeds/ entries"
fi

archive_version="$(tar -xOf "$UPLOAD/$BACKEND_ARCHIVE" ./app/main.py | sed -n 's/.*version="\([0-9][0-9.]*\)".*/\1/p' | tail -1)"
[ "$archive_version" = "$VERSION" ] || die "app version '$archive_version' inside archive != $VERSION"

[ -d "$VENV" ] || die "existing venv missing: $VENV"
[ -x "$VENV/bin/python" ] || die "venv has no executable bin/python: $VENV"
[ -x "$VENV/bin/uvicorn" ] || die "venv has no executable bin/uvicorn: $VENV"
VENV_REAL="$(readlink -f "$VENV")"
[ -n "$VENV_REAL" ] || die "cannot resolve venv path: $VENV"
case "$VENV_REAL" in
  "$RELEASE"|"$RELEASE"/*) die "venv must not live inside the new release" ;;
esac

[ -f "$STAGING_SCRIPT" ] || die "staging script missing: $STAGING_SCRIPT"

package_seed_files="$(sed -n 's/^seed_files=//p' "$UPLOAD/PACKAGE.txt" | tail -1)"

if [ "$APPLY" != 1 ]; then
  log "dry-run: version=$VERSION ts=$TS"
  log "dry-run: upload=$UPLOAD"
  log "dry-run: release=$RELEASE (must not exist)"
  log "dry-run: source git_head=$(source_value git_head) package=hs-study"
  log "dry-run: package checksums=OK app_version=$archive_version seed_files=${package_seed_files:-unknown}"
  log "dry-run: venv=$VENV (reused read-only; no pip install)"
  log "dry-run: would create 0750 root:$SERVICE_GROUP dirs, extract backend + data/seeds, link .venv, install metadata"
  log "dry-run: would run staging-backend.sh --apply $VERSION $RELEASE (isolated temp SQLite; no production env, no AI upstream)"
  log "dry-run: no dependencies installed, no migration, no seed import, no activation"
  exit 0
fi

if [ "$(id -u)" -eq 0 ]; then
  getent group "$SERVICE_GROUP" >/dev/null 2>&1 || die "service group missing: $SERVICE_GROUP"
  id "$SERVICE_USER" >/dev/null 2>&1 || die "service user missing: $SERVICE_USER"
elif [ "$ALLOW_NONROOT" = "1" ]; then
  log "WARN: HS_ALLOW_NONROOT=1 set; fixture/test mode without root ownership checks"
else
  die "must run as root"
fi

[ ! -e "$RELEASE" ] || die "release appeared while preparing: $RELEASE (refusing to overwrite)"
[ "$RELEASE" = "$RELEASES_ROOT/$VERSION-$TS" ] || die "unexpected release path: $RELEASE"

cleanup_partial() {
  local rc=$?
  set +e
  if [ "$rc" -ne 0 ] && [ "$CREATED" = 1 ] && [ -d "$RELEASE" ] && [ ! -L "$RELEASE" ]; then
    rm -rf -- "$RELEASE"
    log "removed incomplete release: $RELEASE"
  fi
  exit "$rc"
}
trap cleanup_partial EXIT

umask 027
mkdir_args=(-d -m 0750)
if [ "$(id -u)" -eq 0 ]; then
  mkdir_args+=(-o root -g "$SERVICE_GROUP")
fi
CREATED=1
install "${mkdir_args[@]}" "$RELEASE" "$RELEASE/backend" "$RELEASE/data"

log "extracting backend"
tar -xzf "$UPLOAD/$BACKEND_ARCHIVE" -C "$RELEASE/backend"
log "extracting seeds"
tar -xzf "$UPLOAD/$SEEDS_ARCHIVE" -C "$RELEASE/data"

extracted_version="$(sed -n 's/.*version="\([0-9][0-9.]*\)".*/\1/p' "$RELEASE/backend/app/main.py" | tail -1)"
[ "$extracted_version" = "$VERSION" ] || die "extracted app version '$extracted_version' != $VERSION"

ln -s "$VENV" "$RELEASE/.venv"
install -m 0640 "$UPLOAD/SOURCE.txt" "$UPLOAD/PACKAGE.txt" "$UPLOAD/SHA256SUMS" "$RELEASE/"

{
  echo "state=prepared"
  echo "kind=backend"
  echo "version=$VERSION"
  echo "ts=$TS"
  echo "release=$RELEASE"
  echo "upload=$UPLOAD"
  echo "venv=$VENV"
  echo "venv_real=$VENV_REAL"
  echo "source_git_head=$(source_value git_head)"
  echo "app_version=$extracted_version"
  echo "prepared_at=$(date -Iseconds)"
} > "$RELEASE/PREPARED.txt"

if [ "$(id -u)" -eq 0 ]; then
  chown -hR root:"$SERVICE_GROUP" "$RELEASE"
fi
find "$RELEASE" -type d -exec chmod 0750 {} +
find "$RELEASE" -type f -exec chmod 0640 {} +
chmod 0750 "$RELEASE"

if [ "$(id -u)" -eq 0 ]; then
  runuser -u "$SERVICE_USER" -- test -r "$RELEASE/backend/app/main.py" || die "$SERVICE_USER cannot read the release"
  runuser -u "$SERVICE_USER" -- test -x "$RELEASE/.venv/bin/uvicorn" || die "$SERVICE_USER cannot execute the venv uvicorn"
fi

log "release prepared: $RELEASE"
log "venv linked: $RELEASE/.venv -> $VENV"

if [ "$SKIP_STAGING" = "1" ]; then
  log "WARN: HS_SKIP_STAGING=1; isolated staging validation skipped"
else
  log "running isolated staging validation"
  bash "$STAGING_SCRIPT" --apply --port "$STAGE_PORT" "$VERSION" "$RELEASE"
fi

log "PASS prepare-backend $VERSION $TS"
log "next: activate-backend.sh --alembic-head <head> $VERSION $TS $RELEASE <previous-release>"
