#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

DRY=0
UNIT="${HS_UNIT:-hs-study.service}"
STATE_ROOT="${HS_STATE_ROOT:-/var/backups/hs-study}"
APP_ROOT="${HS_APP_ROOT:-/opt/hs-study}"
UNIT_FILE="${HS_UNIT_FILE:-/etc/systemd/system/hs-study.service}"
ETC_DIR="${HS_ETC_DIR:-/etc/hs-study}"
PG_USER="${HS_PG_USER:-postgres}"
PG_HOST="${HS_PG_HOST:-127.0.0.1}"
PG_PORT="${HS_PG_PORT:-5432}"
DB_NAME="${HS_DB_NAME:-study}"
PGBIN="${HS_PGBIN:-/www/server/pgsql/bin}"
VERSION=""
TS=""
PREV_RELEASE=""

log() { printf '[backup-backend] %s\n' "$*"; }
die() { printf '[backup-backend] ERROR: %s\n' "$*" >&2; exit 1; }
step() { printf '\n== %s ==\n' "$*"; }

usage() {
  cat <<'USAGE'
usage: backup-backend.sh [--dry-run] <version> <ts> <previous-release-dir>
env:   HS_STATE_ROOT HS_UNIT HS_APP_ROOT HS_UNIT_FILE HS_ETC_DIR HS_PG_USER HS_PG_HOST HS_PG_PORT HS_DB_NAME HS_PGBIN HS_ALLOW_SAME_VERSION
       HS_BASELINE_CWD (dry-run only override)
notes: baseline is resolved from the live unit WorkingDirectory and must equal
       <previous-release-dir>/backend; state goes to $HS_STATE_ROOT/<version>-<ts>
USAGE
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    -*) die "unknown flag: $1" ;;
    *) break ;;
  esac
done

[ "$#" -eq 3 ] || { usage >&2; die "expected 3 arguments, got $#"; }
VERSION="$1"
TS="$2"
PREV_RELEASE="${3%/}"

[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "invalid version '$VERSION'"
[[ "$TS" =~ ^[0-9]{8}-[0-9]{6}$ ]] || die "invalid ts '$TS' (want YYYYMMDD-HHMMSS)"
[[ "$PREV_RELEASE" = /* ]] || die "previous release must be an absolute path"
[ -d "$PREV_RELEASE" ] || die "previous release dir missing: $PREV_RELEASE"
[ ! -L "$PREV_RELEASE" ] || die "previous release must not be a symlink: $PREV_RELEASE"
[ -f "$PREV_RELEASE/backend/app/main.py" ] || die "previous release has no backend/app/main.py"
[[ "$DB_NAME" =~ ^[A-Za-z0-9_]+$ ]] || die "invalid db name '$DB_NAME'"

DEST="$STATE_ROOT/$VERSION-$TS"

need() { command -v "$1" >/dev/null || die "missing required command: $1"; }
for c in systemctl tar sha256sum install find sort xargs; do need "$c"; done

if [ "$DRY" != 1 ]; then
  [ "$(id -u)" -eq 0 ] || die "must run as root"
fi

if [ "$DRY" = 1 ] && [ -n "${HS_BASELINE_CWD:-}" ]; then
  baseline_cwd="${HS_BASELINE_CWD%/}"
  baseline_src=env
else
  baseline_cwd="$(systemctl show -p WorkingDirectory --value "$UNIT" 2>/dev/null || true)"
  baseline_cwd="${baseline_cwd%/}"
  baseline_src=systemd
fi

if [ -z "$baseline_cwd" ]; then
  [ "$DRY" = 1 ] || die "cannot resolve WorkingDirectory of $UNIT"
  log "dry-run: baseline unresolved (set HS_BASELINE_CWD to exercise checks)"
elif [ ! -d "$baseline_cwd" ]; then
  [ "$DRY" = 1 ] || die "live working dir missing: $baseline_cwd"
  log "dry-run: baseline dir missing: $baseline_cwd"
elif [ "$baseline_cwd" != "$PREV_RELEASE/backend" ]; then
  die "live working dir $baseline_cwd does not match declared previous release $PREV_RELEASE/backend"
else
  case "$baseline_cwd" in
    "$APP_ROOT"/releases/"$VERSION"-*)
      if [ "$DRY" = 1 ]; then
        log "WARN: dry-run baseline is already $VERSION"
      elif [ "${HS_ALLOW_SAME_VERSION:-0}" = 1 ]; then
        log "WARN: baseline is already $VERSION (HS_ALLOW_SAME_VERSION=1)"
      else
        die "live working dir is already $VERSION; set HS_ALLOW_SAME_VERSION=1 if this is intentional"
      fi
      ;;
  esac
fi

if [ "$DRY" = 1 ]; then
  log "dry-run: dest=$DEST"
  log "dry-run: baseline=$baseline_cwd (source=$baseline_src)"
  log "dry-run: would archive systemd unit + /etc/hs-study, service state, baseline release, pg dump of $DB_NAME, checksums"
  log "dry-run: verified stamp would be $DEST/backup-verified.txt"
  exit 0
fi

umask 077
if [ -e "$DEST" ] && [ -n "$(ls -A "$DEST" 2>/dev/null)" ]; then
  die "state dir already populated: $DEST (use a new ts)"
fi
install -d -m 0700 -o root -g root "$DEST"

if [ -x "$PGBIN/pg_dump" ]; then PGDUMP="$PGBIN/pg_dump"; else PGDUMP="$(command -v pg_dump)" || die "pg_dump not found"; fi
if [ -x "$PGBIN/pg_restore" ]; then PGRESTORE="$PGBIN/pg_restore"; else PGRESTORE="$(command -v pg_restore)" || die "pg_restore not found"; fi
if [ -x "$PGBIN/psql" ]; then PSQL="$PGBIN/psql"; else PSQL="$(command -v psql)" || die "psql not found"; fi

step "preflight"
need_kb=$(du -sk "$PREV_RELEASE" | cut -f1)
avail_kb=$(df -Pk "$STATE_ROOT" | awk 'NR==2{print $4}')
[ -n "$avail_kb" ] || die "cannot read free space for $STATE_ROOT"
[ "$avail_kb" -gt $(( need_kb * 12 / 10 )) ] || die "insufficient space: need ~${need_kb}KB, available ${avail_kb}KB"

step "systemd + app config archive"
[ -f "$UNIT_FILE" ] || die "missing $UNIT_FILE"
[ -d "$UNIT_FILE.d" ] || die "missing $UNIT_FILE.d"
[ -d "$ETC_DIR" ] || die "missing $ETC_DIR"
config_paths=("$UNIT_FILE" "$UNIT_FILE.d" "$ETC_DIR")
config_rel=()
for p in "${config_paths[@]}"; do config_rel+=("${p#/}"); done
tar -czf "$DEST/systemd-and-etc.tar.gz" -C / "${config_rel[@]}"
chmod 0600 "$DEST/systemd-and-etc.tar.gz"
tar -tzf "$DEST/systemd-and-etc.tar.gz" > "$DEST/systemd-and-etc.list"
ls -l "$DEST/systemd-and-etc.tar.gz"

step "service state snapshot"
{
  systemctl is-active "$UNIT"
  systemctl show "$UNIT" \
    -p FragmentPath -p DropInPaths -p User -p Group -p WorkingDirectory -p ExecStart \
    -p NoNewPrivileges -p ProtectSystem -p ProtectHome -p PrivateTmp -p PrivateDevices \
    -p ReadWritePaths -p RestrictAddressFamilies -p SystemCallFilter -p CapabilityBoundingSet \
    -p Restart -p UMask
} > "$DEST/service-state.txt" 2>&1
systemctl cat "$UNIT" > "$DEST/systemd-cat.txt" 2>&1 || true
chmod 0600 "$DEST/service-state.txt"

step "release inventory"
{
  ls -la "$APP_ROOT/"
  ls -la "$APP_ROOT/releases/"
  du -sb "$APP_ROOT"/releases/* 2>/dev/null || true
  readlink -f "$APP_ROOT/current" 2>/dev/null || echo "current: absent"
} > "$DEST/releases.txt" 2>&1

step "postgres config archive"
install -d -m 0700 "$DEST/pgconf"
for f in /www/server/pgsql/data/pg_hba.conf /www/server/pgsql/data/postgresql.conf /www/server/pgsql/data/postgresql.auto.conf; do
  if [ -f "$f" ]; then install -m 0600 "$f" "$DEST/pgconf/"; fi
done
ls -l "$DEST/pgconf" > "$DEST/pgconf/list.txt" 2>&1

step "baseline release archive"
base="$(basename "$PREV_RELEASE")"
venv_kind=absent
venv_target=""
venv_archived=none
if [ -L "$PREV_RELEASE/.venv" ]; then
  venv_kind=symlink
  venv_target="$(readlink -f "$PREV_RELEASE/.venv" 2>/dev/null || readlink "$PREV_RELEASE/.venv")"
  venv_archived=link-only
elif [ -d "$PREV_RELEASE/.venv" ]; then
  venv_kind=directory
  venv_archived=content
fi
log "baseline venv: kind=$venv_kind archived=$venv_archived target=${venv_target:-none}"
if [ "$venv_archived" = link-only ]; then
  log "WARN: venv is a symlink; the archive holds the link only and is not a self-contained runtime. Reuse the existing venv read-only; never pip install."
fi
tar -C "$(dirname "$PREV_RELEASE")" -czf "$DEST/baseline-release.tar.gz" "$base"
tar -tzf "$DEST/baseline-release.tar.gz" > "$DEST/baseline-release.list"
grep -Fxq "$base/backend/app/main.py" "$DEST/baseline-release.list" || die "baseline archive lacks $base/backend/app/main.py"
{
  echo "baseline_release=$PREV_RELEASE"
  echo "baseline_cwd=$baseline_cwd"
  echo "baseline_cwd_source=$baseline_src"
  echo "baseline_bytes=$(du -sb "$PREV_RELEASE" | cut -f1)"
  echo "baseline_files=$(find "$PREV_RELEASE" \( -type f -o -type l \) | wc -l)"
  echo "baseline_venv_kind=$venv_kind"
  echo "baseline_venv_readlink=${venv_target:-none}"
  echo "baseline_venv_archived=$venv_archived"
  if [ "$venv_archived" = content ]; then
    echo "baseline_self_contained=yes"
  else
    echo "baseline_self_contained=no"
  fi
  if [ -x "$PREV_RELEASE/.venv/bin/uvicorn" ]; then echo "baseline_venv_uvicorn=present"; else echo "baseline_venv_uvicorn=absent"; fi
} > "$DEST/baseline.txt"
cat "$DEST/baseline.txt"

step "postgres dump"
DUMP="$DEST/study-$VERSION-$TS.dump"
TMPDUMP="$(mktemp /var/tmp/hs-study-dump-XXXXXX.dump)"
rm -f "$TMPDUMP"
sudo -n -u "$PG_USER" "$PGDUMP" -h "$PG_HOST" -p "$PG_PORT" -Fc --no-owner --no-privileges -d "$DB_NAME" -f "$TMPDUMP"
install -m 0600 -o root -g root "$TMPDUMP" "$DUMP"
rm -f "$TMPDUMP"
chmod 0600 "$DUMP"
ls -l "$DUMP"
"$PGRESTORE" -l "$DUMP" > "$DEST/dump-contents.list"
printf 'dump_toc_entries=%s\n' "$(wc -l < "$DEST/dump-contents.list")"

step "postgres restore point"
{
  sudo -n -u "$PG_USER" "$PSQL" -h "$PG_HOST" -p "$PG_PORT" -d "$DB_NAME" -tAc \
    "select 'alembic_head=' || coalesce((select version_num from alembic_version), 'none');"
  sudo -n -u "$PG_USER" "$PSQL" -h "$PG_HOST" -p "$PG_PORT" -d "$DB_NAME" -tAc \
    "select 'tables=' || count(*) from information_schema.tables where table_schema='public';"
  sudo -n -u "$PG_USER" "$PSQL" -h "$PG_HOST" -p "$PG_PORT" -d "$DB_NAME" -tAc \
    "select 'db_size=' || pg_size_pretty(pg_database_size(current_database()));"
  sudo -n -u "$PG_USER" "$PSQL" -h "$PG_HOST" -p "$PG_PORT" -d "$DB_NAME" -tAc \
    "select 'server_version=' || current_setting('server_version');"
} > "$DEST/restore-point.txt" 2>&1
chmod 0600 "$DEST/restore-point.txt"
cat "$DEST/restore-point.txt"

step "scripts snapshot"
if [ "$SCRIPT_DIR" != "$DEST/scripts" ]; then
  install -d -m 0700 "$DEST/scripts"
  cp -a "$SCRIPT_DIR"/. "$DEST/scripts"/
  find "$DEST/scripts" -maxdepth 1 -type f -name '*.sh' -exec chmod 0755 {} +
  chmod 0700 "$DEST/scripts"
  chown -R root:root "$DEST/scripts"
fi
printf '%s\n' "$SCRIPT_DIR" > "$DEST/scripts-source-path.txt"
ls -l "$DEST/scripts"

step "checksums"
(
  cd "$DEST"
  find . -type f ! -name SHA256SUMS ! -name backup.log ! -name backup-verified.txt -print0 \
    | LC_ALL=C sort -z | xargs -0 -r sha256sum > SHA256SUMS
)

step "self-verify"
( cd "$DEST" && sha256sum -c SHA256SUMS --quiet ) || die "checksum verify failed"
tar -tzf "$DEST/systemd-and-etc.tar.gz" >/dev/null || die "systemd archive unreadable"
tar -tzf "$DEST/baseline-release.tar.gz" >/dev/null || die "baseline archive unreadable"
"$PGRESTORE" -l "$DUMP" >/dev/null || die "dump unreadable"
log "checksum_verify=OK systemd_archive=OK baseline_archive=OK dump_readable=OK"

{
  echo "state=verified"
  echo "kind=backend"
  echo "version=$VERSION"
  echo "ts=$TS"
  echo "dest=$DEST"
  echo "baseline_cwd=$baseline_cwd"
  echo "baseline_venv_archived=$venv_archived"
  echo "baseline_self_contained=$( [ "$venv_archived" = content ] && echo yes || echo no )"
  echo "dump=$(basename "$DUMP")"
  echo "verified_at=$(date -Iseconds)"
} > "$DEST/backup-verified.txt"
chmod 0600 "$DEST/backup-verified.txt"

step "summary"
printf 'state=%s\n' "$DEST"
printf "restore_test=none (non-destructive; dump readable + TOC verified)\n"
printf "runtime_deps=reuse existing venv read-only; no pip install performed\n"
du -sh "$DEST"
df -h /var "$APP_ROOT" | sed -n '1,3p'
