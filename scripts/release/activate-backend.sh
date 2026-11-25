#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

DRY=0
UNIT="${HS_UNIT:-hs-study.service}"
STATE_ROOT="${HS_STATE_ROOT:-/var/backups/hs-study}"
RELEASES_ROOT="${HS_RELEASES_ROOT:-/opt/hs-study/releases}"
DROPIN="${HS_DROPIN:-/etc/systemd/system/hs-study.service.d/release.conf}"
PORT="${HS_UVICORN_PORT:-8310}"
HEALTH_URL="${HS_HEALTH_URL:-http://127.0.0.1:$PORT/healthz}"
OPENAPI_URL="${HS_OPENAPI_URL:-http://127.0.0.1:$PORT/openapi.json}"
SERVICE_USER="${HS_SERVICE_USER:-hs-study}"
PG_USER="${HS_PG_USER:-postgres}"
PG_HOST="${HS_PG_HOST:-127.0.0.1}"
PG_PORT="${HS_PG_PORT:-5432}"
DB_NAME="${HS_DB_NAME:-study}"
PGBIN="${HS_PGBIN:-/www/server/pgsql/bin}"
ENV_FILE="${HS_ENV_FILE:-/etc/hs-study/production.env}"
RETRIES="${HS_RETRIES:-15}"
ACTIVE_RETRIES="${HS_ACTIVE_RETRIES:-30}"
RETRY_SLEEP="${HS_RETRY_SLEEP:-1}"
ALEMBIC_HEAD="${HS_ALEMBIC_HEAD:-}"
VERSION=""
TS=""
RELEASE=""
PREV_RELEASE=""
PREV_VERSION=""
SERVE_VERSION=""
ACTIVATE_OK=0
PRE_DROPIN_MODE=""

log() { printf '[activate-backend] %s\n' "$*"; }
die() { printf '[activate-backend] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
usage: activate-backend.sh [--dry-run] <version> <ts> <release-dir> <previous-release-dir>
env:   HS_ALEMBIC_HEAD (required) HS_STATE_ROOT HS_UNIT HS_RELEASES_ROOT HS_DROPIN
       HS_UVICORN_PORT HS_HEALTH_URL HS_OPENAPI_URL HS_SERVICE_USER HS_PG_USER HS_PG_HOST
       HS_PG_PORT HS_DB_NAME HS_PGBIN HS_ENV_FILE HS_ALLOW_SCHEMA_MISMATCH HS_RETRIES HS_ACTIVE_RETRIES
       HS_RETRY_SLEEP
notes: requires a verified backup at $HS_STATE_ROOT/<version>-<ts> and an existing
       drop-in; any failure after the drop-in is written restores the snapshot and
       verifies health, openapi version and working directory before exiting
USAGE
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1; shift ;;
    --alembic-head) [ "$#" -ge 2 ] || die "--alembic-head requires a value"; ALEMBIC_HEAD="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    -*) die "unknown flag: $1" ;;
    *) break ;;
  esac
done

[ "$#" -eq 4 ] || { usage >&2; die "expected 4 arguments, got $#"; }
VERSION="$1"
TS="$2"
RELEASE="${3%/}"
PREV_RELEASE="${4%/}"

[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "invalid version '$VERSION'"
[[ "$TS" =~ ^[0-9]{8}-[0-9]{6}$ ]] || die "invalid ts '$TS' (want YYYYMMDD-HHMMSS)"
[[ "$RELEASE" = /* ]] || die "release dir must be absolute"
[[ "$PREV_RELEASE" = /* ]] || die "previous release must be absolute"
[ -n "$ALEMBIC_HEAD" ] || die "set HS_ALEMBIC_HEAD or --alembic-head (expected schema revision)"
[[ "$DB_NAME" =~ ^[A-Za-z0-9_]+$ ]] || die "invalid db name '$DB_NAME'"
[[ "$PORT" =~ ^[0-9]+$ ]] || die "invalid port '$PORT'"
[[ "$RETRIES" =~ ^[0-9]+$ ]] || die "invalid HS_RETRIES '$RETRIES'"
[[ "$ACTIVE_RETRIES" =~ ^[0-9]+$ ]] || die "invalid HS_ACTIVE_RETRIES '$ACTIVE_RETRIES'"

PREV_VERSION="${PREV_RELEASE##*/}"
PREV_VERSION="${PREV_VERSION%%-*}"
[[ "$PREV_VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || PREV_VERSION=""

STATE="$STATE_ROOT/$VERSION-$TS"
need() { command -v "$1" >/dev/null || die "missing required command: $1"; }
for c in tar sha256sum find sed grep install; do need "$c"; done

step_state() {
  [ -d "$STATE" ] || die "backup state dir missing: $STATE (run backup-backend.sh first)"
  [ -f "$STATE/backup-verified.txt" ] || die "backup not verified: $STATE/backup-verified.txt"
  local line
  for line in "state=verified" "kind=backend" "version=$VERSION" "ts=$TS"; do
    grep -Fxq "$line" "$STATE/backup-verified.txt" || die "backup stamp missing '$line' in $STATE/backup-verified.txt"
  done
  [ -f "$STATE/SHA256SUMS" ] || die "backup has no SHA256SUMS: $STATE"
  ( cd "$STATE" && sha256sum -c SHA256SUMS --quiet ) || die "backup checksum verification failed: $STATE"
  local baseline dump
  baseline="$(sed -n 's/^baseline_cwd=//p' "$STATE/backup-verified.txt" | tail -1)"
  [ "$baseline" = "$PREV_RELEASE/backend" ] || die "backup baseline '$baseline' != '$PREV_RELEASE/backend'"
  dump="$(sed -n 's/^dump=//p' "$STATE/backup-verified.txt" | tail -1)"
  [ -n "$dump" ] || die "backup stamp has no dump entry"
  [ -s "$STATE/$dump" ] || die "backup dump missing or empty: $STATE/$dump"
  log "backup verified: $STATE (baseline $baseline, dump $dump)"
}

step_release() {
  [ -d "$RELEASE" ] || die "release dir missing: $RELEASE"
  [ ! -L "$RELEASE" ] || die "release dir must not be a symlink: $RELEASE"
  case "$RELEASE" in
    "$RELEASES_ROOT"/"$VERSION"-*) ;;
    *) die "release dir $RELEASE is not under $RELEASES_ROOT/$VERSION-*" ;;
  esac
  [ -f "$RELEASE/backend/app/main.py" ] || die "missing $RELEASE/backend/app/main.py"
  [ -x "$RELEASE/.venv/bin/uvicorn" ] || die "missing executable $RELEASE/.venv/bin/uvicorn"
  [ -f "$RELEASE/.venv/bin/python" ] || die "missing $RELEASE/.venv/bin/python"
  if [ -n "$(find "$RELEASE" -maxdepth 0 -perm /022 -print -quit)" ]; then
    die "release dir is group/other writable: $(stat -c '%A' "$RELEASE")"
  fi
  local ver
  ver="$(sed -n 's/.*version="\([0-9.]*\)".*/\1/p' "$RELEASE/backend/app/main.py" | head -1)"
  [ "$ver" = "$VERSION" ] || die "app version '$ver' in release != expected $VERSION"
  log "release version: $ver"
}

step_dropin() {
  [ -f "$DROPIN" ] || die "drop-in missing: $DROPIN; the base unit still points at a stale path, so activation refuses to run without a restorable drop-in"
  local wd
  wd="$(sed -n 's/^WorkingDirectory=//p' "$DROPIN" | tail -1)"
  [ "$wd" = "$PREV_RELEASE/backend" ] || die "drop-in WorkingDirectory '$wd' != '$PREV_RELEASE/backend'"
  [ ! -L "$DROPIN" ] || die "drop-in must not be a symlink: $DROPIN"
  log "drop-in present: $DROPIN (WorkingDirectory $wd)"
}

step_db() {
  if [ "$DRY" = 1 ] && [ "$(id -u)" -ne 0 ]; then
    log "db_head=unverified (dry-run without root)"
    return 0
  fi
  local psql_bin="$PGBIN/psql" head_now
  [ -x "$psql_bin" ] || psql_bin="$(command -v psql)" || die "psql not found"
  if ! head_now="$(sudo -n -u "$PG_USER" "$psql_bin" -h "$PG_HOST" -p "$PG_PORT" -d "$DB_NAME" -tAc \
    "select coalesce((select version_num from alembic_version),'none');")"; then
    die "psql query against $DB_NAME failed"
  fi
  head_now="$(tr -d '[:space:]' <<<"$head_now")"
  [ -n "$head_now" ] || die "cannot read alembic head from $DB_NAME"
  log "db alembic head: $head_now (expected $ALEMBIC_HEAD)"
  if [ "$head_now" != "$ALEMBIC_HEAD" ]; then
    [ "${HS_ALLOW_SCHEMA_MISMATCH:-0}" = "1" ] || die "schema head mismatch; migrate first or set HS_ALLOW_SCHEMA_MISMATCH=1"
    log "WARN: proceeding with schema mismatch by override"
  fi
}

wait_active() {
  local _ i
  for i in $(seq 1 "$ACTIVE_RETRIES"); do
    systemctl is-active --quiet "$UNIT" && return 0
    sleep "$RETRY_SLEEP"
  done
  return 1
}

serving_version() {
  local ver
  if ! ver="$(curl -fsS -m 3 "$OPENAPI_URL" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("info",{}).get("version",""))' 2>/dev/null)"; then
    ver=""
  fi
  printf '%s' "$ver"
}

wait_serving() {
  local want_version="$1" want_dir="$2" i body ver cwd last=""
  for i in $(seq 1 "$RETRIES"); do
    body="$(curl -fsS -m 3 "$HEALTH_URL" 2>/dev/null || true)"
    if grep -q '"status": *"ok"' <<<"$body"; then
      ver="$(serving_version)"
      cwd="$(systemctl show -p WorkingDirectory --value "$UNIT" 2>/dev/null || true)"
      if { [ -z "$want_version" ] || [ "$ver" = "$want_version" ]; } && [ "$cwd" = "$want_dir" ]; then
        SERVE_VERSION="$ver"
        return 0
      fi
      last="health=ok version=${ver:-unknown} cwd=${cwd:-unknown}"
    else
      last="health=unreachable"
    fi
    sleep "$RETRY_SLEEP"
  done
  log "serve check failed: ${last:-no response} (want version=${want_version:-any} cwd=$want_dir)"
  return 1
}

snapshot_scripts() {
  if [ "$SCRIPT_DIR" != "$STATE/scripts" ]; then
    install -d -m 0700 "$STATE/scripts"
    cp -a "$SCRIPT_DIR"/. "$STATE/scripts"/
    find "$STATE/scripts" -maxdepth 1 -type f -name '*.sh' -exec chmod 0755 {} +
    chmod 0700 "$STATE/scripts"
    chown -R root:root "$STATE/scripts"
  fi
  printf '%s\n' "$SCRIPT_DIR" > "$STATE/scripts-source-path.txt"
}

save_journal() {
  journalctl -u "$UNIT" -n 80 --no-pager > "$STATE/journal-on-failure.txt" 2>&1 || true
  chmod 0600 "$STATE/journal-on-failure.txt" 2>/dev/null || true
  log "journal saved to $STATE/journal-on-failure.txt (contents not printed)"
}

restore_and_verify() {
  set +e
  install -m "$PRE_DROPIN_MODE" -o root -g root "$STATE/pre-activate-release.conf" "$DROPIN" || return 1
  systemctl daemon-reload || return 1
  systemctl restart "$UNIT" || return 1
  wait_active
  wait_serving "$PREV_VERSION" "$PREV_RELEASE/backend" || return 1
  log "restored drop-in and verified: version=${SERVE_VERSION:-any} cwd=$PREV_RELEASE/backend at $HEALTH_URL"
  return 0
}

on_exit() {
  local rc=$?
  set +e
  [ "$ACTIVATE_OK" = 1 ] && return 0
  log "activation failed (rc=$rc); restoring previous drop-in"
  save_journal
  if restore_and_verify; then
    log "previous drop-in restored and verified"
  else
    log "ERROR: restore could not be verified; manual intervention required"
  fi
  return 0
}

step_state
step_release
step_dropin

if [ "$DRY" != 1 ]; then
  [ "$(id -u)" -eq 0 ] || die "must run as root"
  for c in systemctl curl journalctl python3; do need "$c"; done
fi

step_db

if [ "$DRY" = 1 ]; then
  log "dry-run: would write $DROPIN with WorkingDirectory=$RELEASE/backend and port $PORT"
  log "dry-run: would snapshot drop-in to $STATE/pre-activate-release.conf"
  log "dry-run: would daemon-reload, restart $UNIT, then require health, openapi version $VERSION and cwd $RELEASE/backend"
  log "dry-run: rollback after apply would be $STATE/scripts/rollback-backend.sh $VERSION $TS"
  exit 0
fi

[ -f "$ENV_FILE" ] || die "missing $ENV_FILE"
systemctl cat "$UNIT" >/dev/null 2>&1 || die "unit $UNIT is not installed"
pre_cwd="$(systemctl show -p WorkingDirectory --value "$UNIT")"
pre_cwd="${pre_cwd%/}"
log "pre-activate working dir: $pre_cwd"
[ "$pre_cwd" = "$PREV_RELEASE/backend" ] || die "live working dir '$pre_cwd' != declared previous release '$PREV_RELEASE/backend'"
systemctl show -p DropInPaths --value "$UNIT" | tr ' ' '\n' | grep -Fxq "$DROPIN" \
  || log "WARN: $DROPIN not listed in DropInPaths for $UNIT"

sudo -u "$SERVICE_USER" test -r "$RELEASE/backend/app/main.py" || die "$SERVICE_USER cannot read the release"
sudo -u "$SERVICE_USER" test -x "$RELEASE/.venv/bin/uvicorn" || die "$SERVICE_USER cannot execute release uvicorn"

snapshot_scripts
PRE_DROPIN_MODE="$(stat -c '%a' "$DROPIN")"
printf '%s\n' "$PRE_DROPIN_MODE" > "$STATE/pre-activate-dropin-mode.txt"
cp -p "$DROPIN" "$STATE/pre-activate-release.conf"
chmod 0600 "$STATE/pre-activate-release.conf"
printf 'present\n' > "$STATE/pre-activate-dropin-state.txt"
sha256sum "$STATE/pre-activate-release.conf" > "$STATE/pre-activate-release.conf.sha256"
systemctl cat "$UNIT" > "$STATE/pre-activate-systemd-cat.txt" 2>&1 || true
printf '%s\n' "$RELEASE" > "$STATE/activated-release.txt"
printf '%s\n' "$PREV_RELEASE" > "$STATE/previous-release.txt"
printf '%s\n' "$ALEMBIC_HEAD" > "$STATE/expected-alembic-head.txt"

trap on_exit EXIT

new_dropin="$STATE/new-release.conf"
cat > "$new_dropin" <<EOF
[Service]
WorkingDirectory=$RELEASE/backend
ExecStart=
ExecStart=$RELEASE/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port $PORT --proxy-headers --forwarded-allow-ips=127.0.0.1
EOF

install -m 0644 -o root -g root "$new_dropin" "$DROPIN" || die "cannot install new drop-in"
rm -f "$new_dropin"

systemctl daemon-reload || die "systemctl daemon-reload failed"
systemctl restart "$UNIT" || die "systemctl restart $UNIT failed"
wait_active || log "WARN: $UNIT did not report active within ${ACTIVE_RETRIES}s"

wait_serving "$VERSION" "$RELEASE/backend" || die "post-activation verification failed (health/openapi version/cwd)"

ACTIVATE_OK=1
systemctl show "$UNIT" -p ActiveState -p SubState -p ExecMainPID -p WorkingDirectory -p ExecStart \
  > "$STATE/post-activate-state.txt" 2>&1 || true
{
  echo "activated_at=$(date -Iseconds)"
  echo "release=$RELEASE"
  echo "served_version=$SERVE_VERSION"
  echo "working_dir=$(systemctl show -p WorkingDirectory --value "$UNIT")"
  echo "health=$(curl -fsS -m 3 "$HEALTH_URL" 2>/dev/null | head -c 400)"
} > "$STATE/activation-result.txt"

log "active: $(systemctl show -p ActiveState --value "$UNIT")/$(systemctl show -p SubState --value "$UNIT")"
log "served version: $SERVE_VERSION (cwd $RELEASE/backend)"
log "state scripts: $STATE/scripts"
if [ -x "$STATE/scripts/rollback-backend.sh" ]; then
  log "rollback command: $STATE/scripts/rollback-backend.sh $VERSION $TS"
else
  log "WARN: rollback script missing at $STATE/scripts/rollback-backend.sh"
fi
