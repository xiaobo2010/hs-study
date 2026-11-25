#!/usr/bin/env bash
set -Eeuo pipefail

APPLY=0
RESTORE=0
ROLE=""
STATE=""
LIMIT_MB=101

usage() {
  printf '%s\n' 'usage: configure-upload-limit.sh --role frontend|frontend-auth|backend --state <verified-backup-dir> [--limit-mb 101] [--apply|--restore]'
}
die() { printf '[upload-limit] ERROR: %s\n' "$*" >&2; exit 1; }
while [ "$#" -gt 0 ]; do
  case "$1" in
    --role) ROLE="${2:?}"; shift 2 ;;
    --state) STATE="${2:?}"; shift 2 ;;
    --limit-mb) LIMIT_MB="${2:?}"; shift 2 ;;
    --apply) APPLY=1; shift ;;
    --restore) RESTORE=1; APPLY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "unknown argument: $1" ;;
  esac
done
case "$ROLE" in
  frontend) DEFAULT_CONF=/etc/nginx/sites-enabled/study.conf; LOCATION=/api/ ;;
  frontend-auth) DEFAULT_CONF=/etc/nginx/sites-enabled/study.conf; LOCATION='= /_study_auth' ;;
  backend) DEFAULT_CONF=/www/server/panel/vhost/nginx/study-api.xiaobocloud.fun.conf; LOCATION=/ ;;
  *) die '--role must be frontend, frontend-auth or backend' ;;
esac
[[ "$STATE" = /* ]] || die '--state must be absolute'
[[ "$LIMIT_MB" =~ ^[1-9][0-9]{0,2}$ ]] || die 'invalid upload size'
[ "$LIMIT_MB" -ge 101 ] && [ "$LIMIT_MB" -le 256 ] || die 'upload proxy limit must be 101..256 MiB'
CONF="${HS_NGINX_CONF:-$DEFAULT_CONF}"
NGINX="${HS_NGINX:-nginx}"
UNIT="${HS_NGINX_UNIT:-nginx}"
STAMP="$STATE/backup-verified.txt"
[ -f "$STAMP" ] || die 'verified release backup required'
grep -Fxq 'state=verified' "$STAMP" || die 'backup is not verified'
BACKUP_ROLE="${ROLE%-auth}"
grep -Fxq "kind=$BACKUP_ROLE" "$STAMP" || die 'backup role mismatch'
(cd "$STATE" && sha256sum -c SHA256SUMS --quiet) || die 'backup checksums failed'
[ -f "$CONF" ] || die 'nginx configuration missing'
BASE="$STATE/upload-limit-$ROLE"
DESIRED="${LIMIT_MB}m"
EXPECTED=""
if [ "$RESTORE" = 1 ]; then
  [ -f "$BASE.values" ] || die 'no previous upload-limit change'
  sha256sum -c "$BASE.SHA256SUMS" --quiet || die 'upload-limit rollback checksums failed'
  EXPECTED="$(sed -n 's/^new=//p' "$BASE.values")"
  DESIRED="$(sed -n 's/^old=//p' "$BASE.values")"
  [[ "$EXPECTED" =~ ^([0-9]+[kKmMgG]?|inherit)$ && "$DESIRED" =~ ^([0-9]+[kKmMgG]?|inherit)$ ]] || die 'invalid rollback values'
fi
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
VALUES="$(python3 - "$CONF" "$TMP" "$LOCATION" "$DESIRED" "$EXPECTED" <<'PY'
import re
import sys
from pathlib import Path

source, target, location, desired, expected = sys.argv[1:]
text = Path(source).read_text()
pattern = r'(?m)^(\s*)location\s+' + re.escape(location) + r'\s*\{'
matches = list(re.finditer(pattern, text))
if len(matches) != 1:
    raise SystemExit('expected one upload proxy location')
start = matches[0].end()
depth = 1
end = start
while depth and end < len(text):
    depth += (text[end] == '{') - (text[end] == '}')
    end += 1
if depth:
    raise SystemExit('unbalanced location')
block = text[start:end - 1]
if 'proxy_pass ' not in block:
    raise SystemExit('target is not a proxy location')
limits = list(re.finditer(r'(?m)^(\s*client_max_body_size\s+)(\d+[kKmMgG]?)(\s*;[^\n]*)$', block))
optional = location == '= /_study_auth'
if len(limits) > 1 or (not limits and not optional):
    raise SystemExit('expected one explicit upload limit')
if optional and ('internal;' not in block or 'proxy_pass_request_body off;' not in block):
    raise SystemExit('expected internal authorization without request body forwarding')
match = limits[0] if limits else None
old = match[2] if match else 'inherit'
if expected and old != expected:
    raise SystemExit('upload limit changed after release; refusing rollback')
if match and desired == 'inherit':
    new = block[:match.start()] + block[match.end():]
elif match:
    new = block[:match.start(2)] + desired + block[match.end(2):]
elif desired == 'inherit':
    new = block
else:
    new = '\n        client_max_body_size ' + desired + ';' + block
Path(target).write_text(text[:start] + new + text[end - 1:])
print(f'old={old}\nnew={desired}')
PY
)"
printf '[upload-limit] role=%s config=%s\n%s\n' "$ROLE" "$CONF" "$VALUES"
if cmp -s "$CONF" "$TMP"; then
  printf '[upload-limit] already configured\n'
  exit 0
fi
if [ "$APPLY" != 1 ]; then
  printf '[upload-limit] dry-run; pass --apply to write and reload\n'
  exit 0
fi
[ "$(id -u)" -eq 0 ] || die 'must run as root'
if [ "$RESTORE" != 1 ]; then
  [ ! -e "$BASE.before" ] || die 'upload limit backup already exists'
  install -m 0600 "$CONF" "$BASE.before"
  printf '%s\n' "$VALUES" > "$BASE.values"
  chmod 0600 "$BASE.values"
  sha256sum "$BASE.before" "$BASE.values" > "$BASE.SHA256SUMS"
fi
MODE="$(stat -c '%a' "$CONF")"
CURRENT="$(mktemp)"
cp -p "$CONF" "$CURRENT"
SUCCESS=0
recover() {
  local rc=$?
  if [ "$SUCCESS" != 1 ]; then
    install -m "$MODE" "$CURRENT" "$CONF"
    "$NGINX" -t > "$BASE.recovery-test.log" 2>&1 && systemctl reload "$UNIT" || printf '[upload-limit] automatic recovery needs inspection\n' >&2
  fi
  rm -f "$TMP" "$CURRENT"
  return "$rc"
}
trap recover EXIT
install -m "$MODE" "$TMP" "$CONF"
"$NGINX" -t > "$BASE.nginx-test.log" 2>&1
systemctl reload "$UNIT"
SUCCESS=1
printf '[upload-limit] applied; nginx test and reload passed\n'
