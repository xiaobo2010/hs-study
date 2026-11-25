#!/usr/bin/env bash
set -Eeuo pipefail

DRY=0
STATE_ROOT="${HS_STATE_ROOT:-/var/backups/hs-study}"
CONF="${HS_NGINX_CONF:-/etc/nginx/sites-enabled/study.conf}"
NGINX="${HS_NGINX:-nginx}"
FE_HOST="${HS_FE_HOST:-study.xiaobocloud.fun}"
FE_HEALTH_URL="${HS_FE_HEALTH_URL:-https://127.0.0.1/}"
VERSION=""
TS=""

log() { printf '[fe-rollback] %s\n' "$*"; }
die() { printf '[fe-rollback] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
usage: rollback-frontend.sh [--dry-run] <version> <ts>
env:   HS_STATE_ROOT HS_NGINX_CONF HS_NGINX HS_FE_ROOT HS_FE_HOST HS_FE_HEALTH_URL
notes: restores study.conf as captured before activation, keeps the SSO gate and the
       pki-validation root, and re-runs nginx -t before reloading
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

for c in sha256sum install grep sed; do command -v "$c" >/dev/null || die "missing required command: $c"; done
[ -d "$STATE" ] || die "state dir missing: $STATE"
[ -f "$STATE/backup-verified.txt" ] || die "backup stamp missing: $STATE/backup-verified.txt"
for line in "state=verified" "kind=frontend" "version=$VERSION" "ts=$TS"; do
  grep -Fxq "$line" "$STATE/backup-verified.txt" || die "backup stamp missing '$line' in $STATE/backup-verified.txt"
done
[ -f "$STATE/study.conf.pre-activate" ] || die "snapshot missing: $STATE/study.conf.pre-activate"
[ -f "$STATE/study.conf.pre-activate.sha256" ] || die "snapshot checksum missing in $STATE"
( cd "$STATE" && sha256sum -c study.conf.pre-activate.sha256 --quiet ) || die "snapshot checksum mismatch"
[ -f "$CONF" ] || die "nginx config missing: $CONF"

log "state scripts: $STATE/scripts"
[ -d "$STATE/scripts" ] || log "WARN: state scripts copy missing at $STATE/scripts"
log "restore target: $CONF"
log "previous root: $(sed -n '1p' "$STATE/frontend-previous-root.txt" 2>/dev/null || echo unknown)"

if [ "$DRY" = 1 ]; then
  log "dry-run: would archive current $CONF, install the snapshot, run nginx -t, reload, and probe $FE_HEALTH_URL"
  exit 0
fi

[ "$(id -u)" -eq 0 ] || die "must run as root"
for c in systemctl curl; do command -v "$c" >/dev/null || die "missing required command: $c"; done

conf_mode="$(stat -c '%a' "$CONF")"
cp -p "$CONF" "$STATE/study.conf.failed-$(date +%Y%m%d-%H%M%S)"
install -m "$conf_mode" -o root -g root "$STATE/study.conf.pre-activate" "$CONF"

if ! "$NGINX" -t > "$STATE/nginx-test-rollback.txt" 2>&1; then
  die "restored config fails nginx -t; inspect $CONF and $STATE/nginx-test-rollback.txt"
fi
if ! systemctl reload nginx; then
  die "config restored but nginx reload failed; inspect $CONF"
fi

status="$(curl -k -sS -m 5 -o /dev/null -w '%{http_code}' -H "Host: $FE_HOST" "$FE_HEALTH_URL" 2>/dev/null || true)"
case "$status" in
  200|301|302|401|403) ;;
  *) die "config restored and reloaded but local probe status=$status; inspect $CONF" ;;
esac

{
  echo "rolled_back_at=$(date -Iseconds)"
  echo "restored_root=$(grep -E '^ {4}root[[:space:]]+/[^;]+/dist;' "$CONF" | sed -E 's/.*root[[:space:]]+([^;]+);.*/\1/' | head -1)"
  echo "probe_status=$status"
} > "$STATE/frontend-rollback-result.txt"

log "restored root: $(grep -E '^ {4}root[[:space:]]+/[^;]+/dist;' "$CONF" | sed -E 's/.*root[[:space:]]+([^;]+);.*/\1/' | head -1)"
log "local probe status: $status"
log "nginx reloaded; EdgeOne cache untouched"
