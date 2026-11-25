#!/usr/bin/env bash
set -Eeuo pipefail

DRY=0
UNIT="${HS_UNIT:-hs-study.service}"
STATE_ROOT="${HS_STATE_ROOT:-/var/backups/hs-study}"
DROPIN="${HS_DROPIN:-/etc/systemd/system/hs-study.service.d/release.conf}"
PORT="${HS_UVICORN_PORT:-8310}"
HEALTH_URL="${HS_HEALTH_URL:-http://127.0.0.1:$PORT/healthz}"
OPENAPI_URL="${HS_OPENAPI_URL:-http://127.0.0.1:$PORT/openapi.json}"
RETRIES="${HS_RETRIES:-15}"
ACTIVE_RETRIES="${HS_ACTIVE_RETRIES:-30}"
RETRY_SLEEP="${HS_RETRY_SLEEP:-1}"
VERSION=""
TS=""

log() { printf '[rollback-backend] %s\n' "$*"; }
die() { printf '[rollback-backend] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
usage: rollback-backend.sh [--dry-run] <version> <ts>
env:   HS_STATE_ROOT HS_UNIT HS_DROPIN HS_UVICORN_PORT HS_HEALTH_URL HS_OPENAPI_URL
       HS_RETRIES HS_ACTIVE_RETRIES HS_RETRY_SLEEP
notes: restores the drop-in snapshot taken before activation; the drop-in is never
       removed because the base unit still points at a stale path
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

[ "$#" -eq 2 ] || { usage >&2; die "expected 2 arguments, got $#"; }
VERSION="$1"
TS="$2"

[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "invalid version '$VERSION'"
[[ "$TS" =~ ^[0-9]{8}-[0-9]{6}$ ]] || die "invalid ts '$TS' (want YYYYMMDD-HHMMSS)"

STATE="$STATE_ROOT/$VERSION-$TS"
[ -d "$STATE" ] || die "state dir missing: $STATE"
[ -f "$STATE/backup-verified.txt" ] || die "backup stamp missing: $STATE/backup-verified.txt"
for line in "state=verified" "kind=backend" "version=$VERSION" "ts=$TS"; do
  grep -Fxq "$line" "$STATE/backup-verified.txt" || die "backup stamp missing '$line' in $STATE/backup-verified.txt"
done
[ -f "$STATE/pre-activate-dropin-state.txt" ] || die "pre-activate drop-in state missing in $STATE"
[ "$(cat "$STATE/pre-activate-dropin-state.txt")" = "present" ] \
  || die "pre-activate drop-in state is not 'present' in $STATE; refusing to remove the drop-in"
[ -f "$STATE/pre-activate-release.conf" ] || die "drop-in snapshot missing: $STATE/pre-activate-release.conf"
[ -f "$STATE/pre-activate-release.conf.sha256" ] || die "drop-in snapshot checksum missing in $STATE"
( cd "$STATE" && sha256sum -c pre-activate-release.conf.sha256 --quiet ) || die "drop-in snapshot checksum mismatch"

previous_release="$(sed -n '1p' "$STATE/previous-release.txt" 2>/dev/null || true)"
prev_version=""
if [ -n "$previous_release" ]; then
  prev_version="${previous_release##*/}"
  prev_version="${prev_version%%-*}"
  [[ "$prev_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || prev_version=""
fi

log "state scripts: $STATE/scripts"
[ -d "$STATE/scripts" ] || log "WARN: state scripts copy missing at $STATE/scripts"
log "restore target: $DROPIN"
log "previous release: ${previous_release:-unknown}"

if [ "$DRY" = 1 ]; then
  log "dry-run: would restore $STATE/pre-activate-release.conf to $DROPIN, daemon-reload, restart $UNIT"
  log "dry-run: would require health $HEALTH_URL, openapi version ${prev_version:-unknown} and the restored working dir"
  exit 0
fi

[ "$(id -u)" -eq 0 ] || die "must run as root"
for c in systemctl curl journalctl python3; do command -v "$c" >/dev/null || die "missing required command: $c"; done

save_journal() {
  journalctl -u "$UNIT" -n 80 --no-pager > "$STATE/journal-on-failure.txt" 2>&1 || true
  chmod 0600 "$STATE/journal-on-failure.txt" 2>/dev/null || true
  log "journal saved to $STATE/journal-on-failure.txt (contents not printed)"
}

serving_version() {
  local ver
  if ! ver="$(curl -fsS -m 3 "$OPENAPI_URL" 2>/dev/null | python3 -c 'import json,sys; print(json.load(sys.stdin).get("info",{}).get("version",""))' 2>/dev/null)"; then
    ver=""
  fi
  printf '%s' "$ver"
}

dropin_mode="0644"
[ -f "$STATE/pre-activate-dropin-mode.txt" ] && dropin_mode="$(cat "$STATE/pre-activate-dropin-mode.txt")"
install -m "$dropin_mode" -o root -g root "$STATE/pre-activate-release.conf" "$DROPIN" || die "cannot restore drop-in"
systemctl daemon-reload || die "daemon-reload failed after restoring drop-in"
systemctl restart "$UNIT" || die "restart failed after restoring drop-in"

wait_active=0
for _ in $(seq 1 "$ACTIVE_RETRIES"); do
  if systemctl is-active --quiet "$UNIT"; then wait_active=1; break; fi
  sleep "$RETRY_SLEEP"
done
[ "$wait_active" = 1 ] || log "WARN: $UNIT not active after ${ACTIVE_RETRIES}s"

health_ok=0
health_body=""
served_version=""
last=""
for _ in $(seq 1 "$RETRIES"); do
  health_body="$(curl -fsS -m 3 "$HEALTH_URL" 2>/dev/null || true)"
  if grep -q '"status": *"ok"' <<<"$health_body"; then
    served_version="$(serving_version)"
    if { [ -z "$prev_version" ] || [ "$served_version" = "$prev_version" ]; } \
      && [ "$(systemctl show -p WorkingDirectory --value "$UNIT" 2>/dev/null || true)" = "${previous_release}/backend" ]; then
      health_ok=1
      break
    fi
    last="health=ok version=${served_version:-unknown}"
  else
    last="health=unreachable"
  fi
  sleep "$RETRY_SLEEP"
done

if [ "$health_ok" != 1 ]; then
  save_journal
  die "rollback verification failed (${last:-no response}); inspect $STATE/journal-on-failure.txt"
fi

log "restored working dir: $(systemctl show -p WorkingDirectory --value "$UNIT")"
log "served version: ${served_version:-unknown} (expected ${prev_version:-any})"
log "note: database was not touched; restore the dump only if a migration ran"
