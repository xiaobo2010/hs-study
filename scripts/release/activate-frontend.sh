#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

APPLY=0
STATE_ROOT="${HS_STATE_ROOT:-/var/backups/hs-study}"
CONF="${HS_NGINX_CONF:-/etc/nginx/sites-enabled/study.conf}"
NGINX="${HS_NGINX:-nginx}"
FE_ROOT="${HS_FE_ROOT:-/www/study}"
FE_HOST="${HS_FE_HOST:-study.xiaobocloud.fun}"
FE_HEALTH_PORT="${HS_FE_HEALTH_PORT:-443}"
FE_HEALTH_URL="${HS_FE_HEALTH_URL:-https://$FE_HOST/}"
RETRIES="${HS_RETRIES:-10}"
RETRY_SLEEP="${HS_RETRY_SLEEP:-1}"
MANIFEST="${HS_FRONTEND_MANIFEST:-}"
VERSION=""
TS=""
NEW_DIST=""
PREV_FRONTEND=""
APPLY_OK=0
LAST_STATUS=""

log() { printf '[fe-activate] %s\n' "$*"; }
die() { printf '[fe-activate] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
usage: activate-frontend.sh [--apply] [--manifest <file>] <version> <ts> <new-dist> <previous-dist>
env:   HS_STATE_ROOT HS_NGINX_CONF HS_NGINX HS_FE_ROOT HS_FE_HOST HS_FE_HEALTH_URL HS_FE_HEALTH_PORT
       HS_FRONTEND_MANIFEST HS_RETRIES HS_RETRY_SLEEP
notes: default is dry-run; only the single server-level root line changes, SSO and the
       pki-validation root stay untouched; any failure after the new config is written
       restores the snapshot, re-tests nginx and verifies the local probe
USAGE
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --apply) APPLY=1; shift ;;
    --dry-run) APPLY=0; shift ;;
    --manifest) [ "$#" -ge 2 ] || die "--manifest requires a value"; MANIFEST="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    -*) die "unknown flag: $1" ;;
    *) break ;;
  esac
done

[ "$#" -eq 4 ] || { usage >&2; die "expected 4 arguments, got $#"; }
VERSION="$1"
TS="$2"
NEW_DIST="${3%/}"
PREV_FRONTEND="${4%/}"

[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "invalid version '$VERSION'"
[[ "$TS" =~ ^[0-9]{8}-[0-9]{6}$ ]] || die "invalid ts '$TS' (want YYYYMMDD-HHMMSS)"
[[ "$RETRIES" =~ ^[0-9]+$ ]] || die "invalid HS_RETRIES '$RETRIES'"
case "$NEW_DIST" in
  "$FE_ROOT"/prepared/*/dist) ;;
  "$FE_ROOT"/staging/*/dist)
    [ "$APPLY" = 1 ] && die "copy the staging dist into $FE_ROOT/prepared/<release>/dist before applying"
    ;;
  *) die "unexpected dist path: $NEW_DIST (expected under $FE_ROOT/prepared/<release>/dist)" ;;
esac
[ -f "$NEW_DIST/index.html" ] || die "index.html missing in $NEW_DIST"
[ -f "$NEW_DIST/sw.js" ] || die "sw.js missing in $NEW_DIST"
[ "$NEW_DIST" != "$PREV_FRONTEND" ] || die "new dist equals previous dist: $NEW_DIST"

STATE="$STATE_ROOT/$VERSION-$TS"
need() { command -v "$1" >/dev/null || die "missing required command: $1"; }
for c in sha256sum install sed grep python3; do need "$c"; done

[ -d "$STATE" ] || die "backup state dir missing: $STATE (run backup-frontend.sh first)"
[ -f "$STATE/backup-verified.txt" ] || die "backup not verified: $STATE/backup-verified.txt"
for line in "state=verified" "kind=frontend" "version=$VERSION" "ts=$TS"; do
  grep -Fxq "$line" "$STATE/backup-verified.txt" || die "backup stamp missing '$line' in $STATE/backup-verified.txt"
done
[ -f "$STATE/SHA256SUMS" ] || die "backup has no SHA256SUMS: $STATE"
( cd "$STATE" && sha256sum -c SHA256SUMS --quiet ) || die "backup checksum verification failed: $STATE"
recorded_root="$(sed -n 's/^active_root=//p' "$STATE/backup-verified.txt" | tail -1)"
[ "$recorded_root" = "$PREV_FRONTEND" ] || die "backup active_root '$recorded_root' != '$PREV_FRONTEND'"
log "backup verified: $STATE (active root $recorded_root)"

[ -f "$CONF" ] || die "nginx config missing: $CONF"
mapfile -t server_roots < <(grep -nE '^ {4}root[[:space:]]+/[^;]+/dist;' "$CONF")
mapfile -t pki_roots < <(grep -nE '^ {8}root[[:space:]]+/[^;]+/dist;' "$CONF")
[ "${#server_roots[@]}" -eq 1 ] || die "expected exactly 1 server-level dist root in $CONF, found ${#server_roots[@]}"
[ "${#pki_roots[@]}" -le 1 ] || die "expected at most 1 pki-validation dist root in $CONF, found ${#pki_roots[@]}"

server_line="${server_roots[0]%%:*}"
old_root="$(sed -E 's#^[0-9]+:[[:space:]]*root[[:space:]]+([^;]+);#\1#' <<<"${server_roots[0]}")"
old_root="${old_root%/}"
pki_root=""
if [ "${#pki_roots[@]}" -eq 1 ]; then
  pki_root="$(sed -E 's#^[0-9]+:[[:space:]]*root[[:space:]]+([^;]+);#\1#' <<<"${pki_roots[0]}")"
  pki_root="${pki_root%/}"
fi
[ "$old_root" = "$PREV_FRONTEND" ] || die "live nginx root '$old_root' != declared previous frontend '$PREV_FRONTEND'"

log "https server root : $old_root"
log "pki root (kept)   : ${pki_root:-none}"
log "target root       : $NEW_DIST"

if [ -n "$MANIFEST" ]; then
  [ -f "$MANIFEST" ] || die "manifest not found: $MANIFEST"
  ( cd "$NEW_DIST" && sha256sum -c "$MANIFEST" --quiet ) || die "new dist checksum verification failed against $MANIFEST"
  log "new dist checksums: OK ($(wc -l < "$MANIFEST") entries)"
fi

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
OLD_ROOT="$old_root" NEW_ROOT="$NEW_DIST" python3 - "$CONF" "$tmp" <<'PY'
import os, re, sys
src, dst = sys.argv[1], sys.argv[2]
old, new = os.environ["OLD_ROOT"], os.environ["NEW_ROOT"]
with open(src, encoding="utf-8") as f:
    text = f.read()
new_text, n = re.subn(
    r"(?m)^( {4}root\s+)" + re.escape(old) + r"(;)",
    lambda m: m.group(1) + new + m.group(2),
    text,
)
if n != 1:
    sys.exit(f"expected exactly 1 server-level root replacement, made {n}")
with open(dst, "w", encoding="utf-8") as f:
    f.write(new_text)
print(f"patched={n}")
PY

if ! diff -q <(sed "${server_line}d" "$CONF") <(sed "${server_line}d" "$tmp") >/dev/null; then
  die "rendered config changed more than the server root line; refusing to apply"
fi
log "sso_and_pki_unchanged=OK"

if [ "$APPLY" != 1 ]; then
  log "dry-run: would snapshot $CONF to $STATE/study.conf.pre-activate"
  log "dry-run: would install patched config, run nginx -t, reload, then probe $FE_HEALTH_URL (Host: $FE_HOST)"
  log "dry-run: patched_root=$(sed -n "${server_line}p" "$tmp" | sed -E 's/.*root[[:space:]]+([^;]+);.*/\1/')"
  exit 0
fi

[ "$(id -u)" -eq 0 ] || die "must run as root"
for c in systemctl curl; do need "$c"; done
conf_mode="$(stat -c '%a' "$CONF")"

fe_probe() {
  # 直连回环探测，但保留真实 SNI：其他 vhost 用 ssl_reject_handshake 占着
  # 443 的 default_server，SNI 为 IP 时会直接握手失败（000）。
  curl -k -sS -m 5 -o /dev/null -w '%{http_code}' -H "Host: $FE_HOST" \
    --resolve "$FE_HOST:$FE_HEALTH_PORT:127.0.0.1" "$FE_HEALTH_URL" 2>/dev/null || true
}

fe_status_ok() {
  case "$1" in
    200|301|302|401|403) return 0 ;;
    *) return 1 ;;
  esac
}

wait_fe_status() {
  local i code
  for i in $(seq 1 "$RETRIES"); do
    code="$(fe_probe)"
    if fe_status_ok "$code"; then
      LAST_STATUS="$code"
      return 0
    fi
    LAST_STATUS="$code"
    sleep "$RETRY_SLEEP"
  done
  return 1
}

restore_conf_and_verify() {
  set +e
  install -m "$conf_mode" -o root -g root "$STATE/study.conf.pre-activate" "$CONF" || return 1
  "$NGINX" -t > "$STATE/nginx-test-restore.txt" 2>&1 || return 1
  systemctl reload nginx || return 1
  wait_fe_status || return 1
  log "restored $CONF and verified nginx -t, reload and probe status=$LAST_STATUS"
  return 0
}

on_exit() {
  local rc=$?
  set +e
  [ "$APPLY_OK" = 1 ] && return 0
  log "activation failed (rc=$rc); restoring previous $CONF"
  rm -f "$tmp"
  if restore_conf_and_verify; then
    log "previous config restored and verified"
  else
    log "ERROR: restore could not be verified; inspect $CONF and $STATE/nginx-test-restore.txt"
  fi
  return 0
}

install -d -m 0700 "$STATE"
if [ "$SCRIPT_DIR" != "$STATE/scripts" ]; then
  install -d -m 0700 "$STATE/scripts"
  cp -a "$SCRIPT_DIR"/. "$STATE/scripts"/
  find "$STATE/scripts" -maxdepth 1 -type f -name '*.sh' -exec chmod 0755 {} +
  chmod 0700 "$STATE/scripts"
  chown -R root:root "$STATE/scripts"
fi
printf '%s\n' "$SCRIPT_DIR" > "$STATE/scripts-source-path.txt"
cp -p "$CONF" "$STATE/study.conf.pre-activate"
chmod 0600 "$STATE/study.conf.pre-activate"
sha256sum "$STATE/study.conf.pre-activate" > "$STATE/study.conf.pre-activate.sha256"
printf '%s\n' "$old_root" > "$STATE/frontend-previous-root.txt"
printf '%s\n' "$NEW_DIST" > "$STATE/frontend-active-root.txt"
[ -n "$pki_root" ] && printf '%s\n' "$pki_root" > "$STATE/frontend-pki-root-untouched.txt"
printf 'index_html_sha256=%s\n' "$(sha256sum "$NEW_DIST/index.html" | cut -d' ' -f1)" > "$STATE/frontend-new-dist.txt"
printf 'sw_sha256=%s\n' "$(sha256sum "$NEW_DIST/sw.js" | cut -d' ' -f1)" >> "$STATE/frontend-new-dist.txt"
printf 'dist_files=%s\n' "$(find "$NEW_DIST" -type f | wc -l)" >> "$STATE/frontend-new-dist.txt"

trap on_exit EXIT

install -m "$conf_mode" -o root -g root "$tmp" "$CONF" || die "cannot install patched config"
rm -f "$tmp"

if ! "$NGINX" -t > "$STATE/nginx-test-new.txt" 2>&1; then
  die "nginx -t failed with the new root"
fi
systemctl reload nginx || die "systemctl reload nginx failed"
wait_fe_status || die "local probe status=$LAST_STATUS after reload"

APPLY_OK=1
cp -p "$CONF" "$STATE/study.conf.post-activate"
{
  echo "activated_at=$(date -Iseconds)"
  echo "active_root=$NEW_DIST"
  echo "previous_root=$old_root"
  echo "probe_status=$LAST_STATUS"
  echo "pki_root=${pki_root:-none}"
} > "$STATE/frontend-activation-result.txt"

log "active server root: $(grep -E '^ {4}root[[:space:]]+/[^;]+/dist;' "$CONF" | sed -E 's/.*root[[:space:]]+([^;]+);.*/\1/')"
log "pki root untouched : ${pki_root:-none}"
log "local probe status : $LAST_STATUS (SSO-gated codes accepted)"
log "state scripts: $STATE/scripts"
if [ -x "$STATE/scripts/rollback-frontend.sh" ]; then
  log "rollback command: $STATE/scripts/rollback-frontend.sh $VERSION $TS"
else
  log "WARN: rollback script missing at $STATE/scripts/rollback-frontend.sh"
fi
