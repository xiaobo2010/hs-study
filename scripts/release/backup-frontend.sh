#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

DRY=0
STATE_ROOT="${HS_STATE_ROOT:-/var/backups/hs-study}"
CONF="${HS_NGINX_CONF:-/etc/nginx/sites-enabled/study.conf}"
NGINX="${HS_NGINX:-nginx}"
FE_ROOT="${HS_FE_ROOT:-/www/study}"
NGINX_DIR="${HS_NGINX_DIR:-/etc/nginx}"
CERT_DIR="${HS_CERT_DIR:-/etc/letsencrypt}"
UPSTREAM_FILE="${HS_UPSTREAM_FILE:-/etc/hs-study/origin-upstream.conf}"
VERSION=""
TS=""
PREV_FRONTEND=""

log() { printf '[backup-frontend] %s\n' "$*"; }
die() { printf '[backup-frontend] ERROR: %s\n' "$*" >&2; exit 1; }
step() { printf '\n== %s ==\n' "$*"; }

usage() {
  cat <<'USAGE'
usage: backup-frontend.sh [--dry-run] <version> <ts> <previous-frontend-dist>
env:   HS_STATE_ROOT HS_NGINX_CONF HS_NGINX HS_FE_ROOT HS_NGINX_DIR HS_CERT_DIR HS_UPSTREAM_FILE
notes: the live nginx server-level root is resolved from the config and must equal
       <previous-frontend-dist>; the pki-validation root is recorded but never changed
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
PREV_FRONTEND="${3%/}"

[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "invalid version '$VERSION'"
[[ "$TS" =~ ^[0-9]{8}-[0-9]{6}$ ]] || die "invalid ts '$TS' (want YYYYMMDD-HHMMSS)"
[[ "$PREV_FRONTEND" = /* ]] || die "previous frontend must be an absolute path"
[ -f "$CONF" ] || die "nginx config missing: $CONF"

DEST="$STATE_ROOT/$VERSION-$TS"

need() { command -v "$1" >/dev/null || die "missing required command: $1"; }
for c in tar sha256sum install find sort xargs grep sed; do need "$c"; done

mapfile -t server_roots < <(grep -nE '^ {4}root[[:space:]]+/[^;]+/dist;' "$CONF")
mapfile -t pki_roots < <(grep -nE '^ {8}root[[:space:]]+/[^;]+/dist;' "$CONF")
[ "${#server_roots[@]}" -eq 1 ] || die "expected exactly 1 server-level dist root in $CONF, found ${#server_roots[@]}"
[ "${#pki_roots[@]}" -le 1 ] || die "expected at most 1 pki-validation dist root in $CONF, found ${#pki_roots[@]}"

active_root="$(sed -E 's#^[0-9]+:[[:space:]]*root[[:space:]]+([^;]+);#\1#' <<<"${server_roots[0]}")"
active_root="${active_root%/}"
pki_root=""
if [ "${#pki_roots[@]}" -eq 1 ]; then
  pki_root="$(sed -E 's#^[0-9]+:[[:space:]]*root[[:space:]]+([^;]+);#\1#' <<<"${pki_roots[0]}")"
  pki_root="${pki_root%/}"
fi

[ "$active_root" = "$PREV_FRONTEND" ] || die "live nginx root $active_root does not match declared previous frontend $PREV_FRONTEND"
[ -d "$active_root" ] || die "live nginx root dir missing: $active_root"
[ -f "$active_root/index.html" ] || die "live nginx root has no index.html: $active_root"
[ -f "$active_root/sw.js" ] || log "WARN: live nginx root has no sw.js: $active_root"

if [ "$DRY" = 1 ]; then
  log "dry-run: dest=$DEST"
  log "dry-run: active_root=$active_root"
  log "dry-run: pki_root=${pki_root:-none} (kept untouched)"
  log "dry-run: would archive nginx config (root-only 0700), active dist + full checksums, cert metadata, layout"
  log "dry-run: live dist files=$(find "$active_root" -type f | wc -l)"
  exit 0
fi

[ "$(id -u)" -eq 0 ] || die "must run as root"
umask 077
if [ -e "$DEST" ] && [ -n "$(ls -A "$DEST" 2>/dev/null)" ]; then
  die "state dir already populated: $DEST (use a new ts)"
fi
install -d -m 0700 -o root -g root "$DEST"

step "nginx config archive"
install -d -m 0700 "$DEST/nginx"
for f in nginx.conf mime.types; do
  if [ -f "$NGINX_DIR/$f" ]; then install -m 0600 "$NGINX_DIR/$f" "$DEST/nginx/"; fi
done
for d in sites-enabled conf.d snippets; do
  if [ -d "$NGINX_DIR/$d" ]; then cp -rp "$NGINX_DIR/$d" "$DEST/nginx/"; fi
done
if [ -f "$UPSTREAM_FILE" ]; then install -m 0600 "$UPSTREAM_FILE" "$DEST/nginx/"; fi
tar -czf "$DEST/nginx-config.tar.gz" -C "$DEST" nginx
chmod 0600 "$DEST/nginx-config.tar.gz"
tar -tzf "$DEST/nginx-config.tar.gz" > "$DEST/nginx-config.list"
install -m 0600 "$CONF" "$DEST/study.conf.snapshot"
printf 'config_sha256=%s\n' "$(sha256sum "$DEST/study.conf.snapshot" | cut -d' ' -f1)" > "$DEST/nginx-config.txt"
printf 'active_root=%s\npki_root=%s\n' "$active_root" "${pki_root:-none}" >> "$DEST/nginx-config.txt"
cat "$DEST/nginx-config.txt"
if "$NGINX" -t > "$DEST/nginx-test.txt" 2>&1; then
  log "nginx_test=OK"
else
  log "WARN: nginx_test=FAIL (recorded in nginx-test.txt)"
fi

step "tls certificate inventory (metadata only, no key material)"
{
  for d in "$CERT_DIR"/live/*/; do
    [ -d "$d" ] || continue
    printf '%s\n' "$d"
    for f in fullchain.pem cert.pem chain.pem privkey.pem; do
      [ -e "$d$f" ] && printf '  %-14s %s\n' "$f" "$(stat -c '%s bytes %y' "$d$f")"
    done
    if [ -e "$d/fullchain.pem" ]; then
      printf '  notAfter=%s\n' "$(openssl x509 -in "$d/fullchain.pem" -noout -enddate | cut -d= -f2)"
      printf '  fingerprint=%s\n' "$(openssl x509 -in "$d/fullchain.pem" -noout -fingerprint -sha256 | cut -d= -f2)"
    fi
  done
} > "$DEST/certs.txt" 2>&1 || true

step "frontend dist archive"
dist_parent="$(dirname "$active_root")"
dist_name="$(basename "$active_root")"
tar -C "$dist_parent" -czf "$DEST/baseline-dist.tar.gz" "$dist_name"
chmod 0600 "$DEST/baseline-dist.tar.gz"
tar -tzf "$DEST/baseline-dist.tar.gz" > "$DEST/baseline-dist.list"
grep -Fxq "$dist_name/index.html" "$DEST/baseline-dist.list" || die "baseline dist archive lacks index.html"
grep -Fxq "$dist_name/sw.js" "$DEST/baseline-dist.list" || log "WARN: baseline dist archive lacks sw.js (recorded manifest still covers all files)"
(
  cd "$dist_parent"
  find "$dist_name" -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum
) > "$DEST/baseline-dist.SHA256SUMS"
( cd "$dist_parent" && sha256sum -c "$DEST/baseline-dist.SHA256SUMS" --quiet ) || die "baseline dist checksum verify failed"
printf 'dist_files=%s\n' "$(wc -l < "$DEST/baseline-dist.SHA256SUMS")" >> "$DEST/nginx-config.txt"

step "layout inventory"
{
  find "$FE_ROOT" -maxdepth 3 -mindepth 1 -printf '%y %10s %TY-%Tm-%Td %TH:%TM %p\n'
} > "$DEST/layout.txt" 2>&1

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
tar -tzf "$DEST/nginx-config.tar.gz" >/dev/null || die "nginx config archive unreadable"
tar -tzf "$DEST/baseline-dist.tar.gz" >/dev/null || die "baseline dist archive unreadable"
log "checksum_verify=OK nginx_archive=OK dist_archive=OK dist_checksums=OK"

{
  echo "state=verified"
  echo "kind=frontend"
  echo "version=$VERSION"
  echo "ts=$TS"
  echo "dest=$DEST"
  echo "active_root=$active_root"
  echo "pki_root=${pki_root:-none}"
  echo "verified_at=$(date -Iseconds)"
} > "$DEST/backup-verified.txt"
chmod 0600 "$DEST/backup-verified.txt"

step "summary"
printf 'state=%s\n' "$DEST"
du -sh "$DEST"
df -h / /var | sed -n '1,3p'
