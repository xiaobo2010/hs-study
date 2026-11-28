#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE_ROOT="${HS_STATE_ROOT:-/var/backups/hs-study}"
RELEASES_ROOT="${HS_RELEASES_ROOT:-/opt/hs-study/releases}"
DB_NAME="${HS_DB_NAME:-study}"
PG_USER="${HS_PG_USER:-postgres}"
PGBIN="${HS_PGBIN:-/www/server/pgsql/bin}"

log() { printf '[deploy-remote] %s\n' "$*"; }
die() { printf '[deploy-remote] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
usage: deploy-remote.sh <action> [safe arguments]
actions:
  verify-upload <package-dir> <version> <ts>
  backup-backend <version> <ts> <previous-backend-release>
  backup-frontend <version> <ts> <previous-frontend-dist>
  prepare-backend <version> <ts> <package-dir> <existing-venv>
  prepare-frontend <version> <ts> <package-dir> <previous-frontend-dist>
  check-deps <new-backend-release>
  alembic-head <new-backend-release>
  migrate <version> <ts> <new-backend-release> <expected-head>
  activate-backend <version> <ts> <new-backend-release> <previous-backend-release> <alembic-head>
  activate-frontend <version> <ts> <prepared-dist> <previous-frontend-dist> <manifest>
  warm-cache <prepared-dist>
notes: must run as root; paths must be absolute, shell-safe and free of '..'.
       warm-cache is best-effort: it fetches /assets/* through the CDN edge and
       never fails the deploy. Override the host with WARM_HOST=<domain>.
USAGE
}

valid_abs() {
  local p="$1"
  [ -n "$p" ] || return 1
  [[ "$p" = /* ]] || return 1
  [[ "$p" =~ ^/[A-Za-z0-9._/-]+$ ]] || return 1
  case "$p" in *..*) return 1 ;; esac
  [ "$p" != "/" ]
}

need_abs() {
  valid_abs "$1" || die "unsafe or non-absolute path: $1"
}

valid_version() { [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; }
valid_ts() { [[ "$1" =~ ^[0-9]{8}-[0-9]{6}$ ]]; }
valid_head() { [[ "$1" =~ ^[0-9a-f]{8,40}$ ]]; }

need_version() { valid_version "$1" || die "invalid version: $1"; }
need_ts() { valid_ts "$1" || die "invalid timestamp: $1"; }

require_root() {
  [ "$(id -u)" -eq 0 ] || die "must run as root (invoke through sudo -n)"
}

source_value() {
  sed -n "s/^$1=//p" "$PKG/SOURCE.txt" | tail -1
}

verify_upload() {
  [ "$#" -eq 3 ] || die "verify-upload expects 3 arguments"
  PKG="$1"
  local version="$2" ts="$3"
  need_abs "$PKG"
  need_version "$version"
  need_ts "$ts"

  [ -d "$PKG" ] || die "package dir missing: $PKG"
  [ -f "$PKG/SOURCE.txt" ] || die "missing $PKG/SOURCE.txt"
  [ -f "$PKG/PACKAGE.txt" ] || die "missing $PKG/PACKAGE.txt"
  [ -f "$PKG/SHA256SUMS" ] || die "missing $PKG/SHA256SUMS"
  [ -f "$PKG/dist-files.SHA256SUMS" ] || die "missing $PKG/dist-files.SHA256SUMS"

  [ "$(source_value package)" = "hs-study" ] || die "SOURCE.txt package is not hs-study"
  [ "$(source_value version)" = "$version" ] || die "SOURCE.txt version mismatch"
  [ "$(source_value ts)" = "$ts" ] || die "SOURCE.txt timestamp mismatch"
  [ "$(source_value dirty_files)" = "0" ] || die "package was built from a dirty tree"
  [[ "$(source_value git_head)" =~ ^[0-9a-f]{40}$ ]] || die "SOURCE.txt git_head is not a full SHA"

  local archive
  for archive in "backend-$version-source.tar.gz" "data-seeds-$version.tar.gz" "frontend-$version-dist.tar.gz"; do
    [ -f "$PKG/$archive" ] || die "missing $PKG/$archive"
    grep -Fq "  $archive" "$PKG/SHA256SUMS" || die "$archive is not listed in SHA256SUMS"
  done
  ( cd "$PKG" && sha256sum -c SHA256SUMS --quiet ) || die "package checksum verification failed in $PKG"
  log "verify-upload=OK version=$version ts=$ts git_head=$(source_value git_head)"
}

backup_backend() {
  [ "$#" -eq 3 ] || die "backup-backend expects 3 arguments"
  local version="$1" ts="$2" prev="$3"
  need_version "$version"
  need_ts "$ts"
  need_abs "$prev"
  [ -d "$prev" ] || die "previous backend release missing: $prev"
  [ ! -L "$prev" ] || die "previous backend release must not be a symlink: $prev"
  [ -f "$prev/backend/app/main.py" ] || die "previous backend release has no backend/app/main.py: $prev"
  [ -x "$SCRIPT_DIR/backup-backend.sh" ] || die "backup-backend.sh missing next to helper"
  local unit="${HS_UNIT:-hs-study.service}" live
  live="$(systemctl show -p WorkingDirectory --value "$unit" 2>/dev/null || true)"
  live="${live%/}"
  [ "$live" = "$prev/backend" ] || die "live systemd WorkingDirectory '$live' != '$prev/backend'"
  log "backup-backend start version=$version ts=$ts previous=$prev live_cwd=$live allow_same_version=1"
  HS_ALLOW_SAME_VERSION=1 bash "$SCRIPT_DIR/backup-backend.sh" "$version" "$ts" "$prev"
  local state="$STATE_ROOT/$version-$ts"
  [ -f "$state/backup-verified.txt" ] || die "backup stamp missing: $state/backup-verified.txt"
  grep -Fxq "baseline_cwd=$prev/backend" "$state/backup-verified.txt" \
    || die "backup stamp baseline_cwd does not match $prev/backend"
  log "backup-backend=OK"
}

backup_frontend() {
  [ "$#" -eq 3 ] || die "backup-frontend expects 3 arguments"
  local version="$1" ts="$2" prev="$3"
  need_version "$version"
  need_ts "$ts"
  need_abs "$prev"
  [ -d "$prev" ] || die "previous frontend dist missing: $prev"
  [ -f "$prev/index.html" ] || die "previous frontend dist has no index.html: $prev"
  [ -x "$SCRIPT_DIR/backup-frontend.sh" ] || die "backup-frontend.sh missing next to helper"
  local conf="${HS_NGINX_CONF:-/etc/nginx/sites-enabled/study.conf}" roots live
  [ -f "$conf" ] || die "nginx config missing: $conf"
  mapfile -t roots < <(grep -nE '^ {4}root[[:space:]]+/[^;]+/dist;' "$conf")
  [ "${#roots[@]}" -eq 1 ] || die "expected exactly 1 server-level dist root in $conf, found ${#roots[@]}"
  live="$(sed -E 's#^[0-9]+:[[:space:]]*root[[:space:]]+([^;]+);#\1#' <<<"${roots[0]}")"
  live="${live%/}"
  [ "$live" = "$prev" ] || die "live nginx root '$live' != '$prev'"
  log "backup-frontend start version=$version ts=$ts previous=$prev live_root=$live"
  bash "$SCRIPT_DIR/backup-frontend.sh" "$version" "$ts" "$prev"
  local state="$STATE_ROOT/$version-$ts"
  [ -f "$state/backup-verified.txt" ] || die "backup stamp missing: $state/backup-verified.txt"
  grep -Fxq "active_root=$prev" "$state/backup-verified.txt" \
    || die "backup stamp active_root does not match $prev"
  log "backup-frontend=OK"
}

prepare_backend() {
  [ "$#" -eq 4 ] || die "prepare-backend expects 4 arguments"
  local version="$1" ts="$2" pkg="$3" venv="$4"
  need_version "$version"
  need_ts "$ts"
  need_abs "$pkg"
  need_abs "$venv"
  [ -x "$SCRIPT_DIR/prepare-backend.sh" ] || die "prepare-backend.sh missing next to helper"
  [ -x "$SCRIPT_DIR/staging-backend.sh" ] || die "staging-backend.sh missing next to helper"
  log "prepare-backend start version=$version ts=$ts venv=$venv"
  HS_STAGE_PORT="${HS_STAGE_PORT:-auto}" HS_SKIP_STAGING=0 \
    bash "$SCRIPT_DIR/prepare-backend.sh" --apply "$version" "$ts" "$pkg" "$venv"
  log "prepare-backend=OK"
}

prepare_frontend() {
  [ "$#" -eq 4 ] || die "prepare-frontend expects 4 arguments"
  local version="$1" ts="$2" pkg="$3" prev="$4"
  need_version "$version"
  need_ts "$ts"
  need_abs "$pkg"
  need_abs "$prev"
  [ -x "$SCRIPT_DIR/prepare-frontend.sh" ] || die "prepare-frontend.sh missing next to helper"
  log "prepare-frontend start version=$version ts=$ts previous=$prev"
  bash "$SCRIPT_DIR/prepare-frontend.sh" --apply "$version" "$ts" "$pkg" "$prev"
  log "prepare-frontend=OK"
}

check_deps() {
  [ "$#" -eq 1 ] || die "check-deps expects 1 argument"
  local release="$1"
  need_abs "$release"
  [ -d "$release/backend" ] || die "release backend missing: $release/backend"
  [ -x "$release/.venv/bin/python" ] || die "release venv python missing: $release/.venv/bin/python"

  log "check-deps start release=$release"
  "$release/.venv/bin/python" - <<'PY'
import importlib
import sys
from importlib.metadata import PackageNotFoundError, version

deps = [
    ("fastapi", "fastapi", (0, 165, 0), (1, 0, 0)),
    ("uvicorn", "uvicorn", (0, 55, 0), (1, 0, 0)),
    ("sqlalchemy", "SQLAlchemy", (2, 1, 0), (3, 0, 0)),
    ("asyncpg", "asyncpg", (0, 32, 0), (1, 0, 0)),
    ("redis", "redis", (8, 2, 0), (9, 0, 0)),
    ("pydantic_settings", "pydantic-settings", (2, 16, 0), (3, 0, 0)),
    ("alembic", "alembic", (1, 20, 0), (2, 0, 0)),
    ("httpx", "httpx", (0, 29, 0), (1, 0, 0)),
    ("multipart", "python-multipart", (0, 0, 34), (1, 0, 0)),
    ("reportlab", "reportlab", (5, 1, 2), (6, 0, 0)),
    ("sympy", "sympy", (1, 13, 0), (2, 0, 0)),
    ("cryptography", "cryptography", (50, 0, 0), (51, 0, 0)),
    ("edge_tts", "edge-tts", (7, 3, 1), (8, 0, 0)),
    ("PIL.Image", "pillow", (13, 0, 0), (14, 0, 0)),
]

def as_tuple(text):
    parts = []
    for piece in str(text).split("."):
        num = ""
        for ch in piece:
            if ch.isdigit():
                num += ch
            else:
                break
        if not num:
            break
        parts.append(int(num))
    return tuple(parts)

bad = []
for module, dist, minimum, maximum in deps:
    try:
        importlib.import_module(module)
    except Exception as exc:
        bad.append(f"{dist}: cannot import {module} ({type(exc).__name__})")
        continue
    try:
        installed = version(dist)
    except PackageNotFoundError:
        bad.append(f"{dist}: distribution metadata missing")
        continue
    installed_t = as_tuple(installed)
    ok = installed_t >= minimum and (maximum is None or installed_t < maximum)
    print(f"dep={dist} module={module} version={installed} {'ok' if ok else 'FAIL'}")
    if not ok:
        bad.append(f"{dist}: {installed} outside [{'.'.join(map(str, minimum))},{'.'.join(map(str, maximum)) if maximum else 'inf'})")

if bad:
    print("venv_dependency_audit=FAIL")
    for item in bad:
        print(f"  {item}")
    print("no pip install was attempted; provision the existing venv manually from reviewed requirements")
    sys.exit(2)
print("venv_dependency_audit=ok (pillow is a new direct dependency)")
PY
  log "check-deps=OK"
}

derive_head() {
  local release="$1" out heads count
  [ -x "$release/.venv/bin/alembic" ] || die "alembic missing in $release/.venv/bin"
  [ -f "$release/backend/alembic.ini" ] || die "alembic.ini missing in $release/backend"
  if ! out="$( cd "$release/backend" && PYTHONDONTWRITEBYTECODE=1 "$release/.venv/bin/alembic" -c alembic.ini heads 2>&1 )"; then
    log "alembic heads failed; output withheld"
    return 1
  fi
  heads="$(printf '%s\n' "$out" | awk 'NF {print $1}' | grep -E '^[0-9a-f]{8,40}$' | LC_ALL=C sort -u || true)"
  count="$(printf '%s\n' "$heads" | awk 'NF' | wc -l | tr -d '[:space:]')"
  [ "$count" = "1" ] || return 1
  printf '%s\n' "$heads"
}

alembic_head() {
  [ "$#" -eq 1 ] || die "alembic-head expects 1 argument"
  local release="$1" head
  need_abs "$release"
  [ -d "$release/backend" ] || die "release backend missing: $release/backend"
  head="$(derive_head "$release")" || die "cannot derive exactly one alembic head from $release"
  valid_head "$head" || die "derived alembic head is invalid"
  printf 'target_alembic_head=%s\n' "$head"
}

verify_backup_state() {
  local kind="$1" state="$2" line dump
  [ -d "$state" ] || die "backup state dir missing: $state"
  [ -f "$state/backup-verified.txt" ] || die "backup not verified: $state/backup-verified.txt"
  for line in "state=verified" "kind=$kind" "version=$VERSION" "ts=$TS"; do
    grep -Fxq "$line" "$state/backup-verified.txt" || die "backup stamp missing '$line'"
  done
  [ -f "$state/SHA256SUMS" ] || die "backup has no SHA256SUMS: $state"
  ( cd "$state" && sha256sum -c SHA256SUMS --quiet ) || die "backup checksum verification failed: $state"
  dump="$(sed -n 's/^dump=//p' "$state/backup-verified.txt" | tail -1)"
  [[ "$dump" =~ ^[A-Za-z0-9._-]+$ ]] || die "backup stamp has no safe dump filename"
  [ -s "$state/$dump" ] || die "backup dump missing or empty: $state/$dump"
  log "backup-verified kind=$kind state=$state dump=$dump"
}

migrate() {
  [ "$#" -eq 4 ] || die "migrate expects 4 arguments"
  VERSION="$1"
  TS="$2"
  local release="$3" expected="$4"
  need_version "$VERSION"
  need_ts "$TS"
  need_abs "$release"
  valid_head "$expected" || die "invalid expected alembic head"
  [[ "$DB_NAME" =~ ^[A-Za-z0-9_]+$ ]] || die "invalid db name '$DB_NAME'"

  local state="$STATE_ROOT/$VERSION-$TS"
  local target current psql sql_file apply_file logfile
  verify_backup_state backend "$state"
  [ -x "$release/.venv/bin/alembic" ] || die "alembic missing in $release/.venv/bin"
  [ -f "$release/backend/alembic.ini" ] || die "alembic.ini missing in $release/backend"
  [ "$(id -u)" -eq 0 ] || die "must run as root"
  command -v sudo >/dev/null || die "sudo is required for owner apply"
  if [ -x "$PGBIN/psql" ]; then
    psql="$PGBIN/psql"
  else
    psql="$(command -v psql)" || die "psql not found"
  fi

  target="$(derive_head "$release")" || die "cannot derive target alembic head from $release"
  [ "$target" = "$expected" ] || die "target head $target != approved expected $expected"
  log "alembic target=$target"

  read_current() {
    local out
    if ! out="$(sudo -n -u "$PG_USER" "$psql" -X -d "$DB_NAME" -tAc "select coalesce((select version_num from alembic_version), 'none');" 2>&1)"; then
      printf '%s\n' "$out" > "$state/migration-current.log"
      chmod 0600 "$state/migration-current.log"
      return 1
    fi
    printf '%s\n' "$out" | tr -d '[:space:]'
  }

  current="$(read_current)" || die "cannot read current alembic head; inspect $state/migration-current.log (contents not printed)"
  [[ "$current" =~ ^[0-9a-f]{8,40}$ ]] || die "cannot determine current alembic head; refusing to guess"
  log "alembic current=$current"

  if [ "$current" = "$target" ]; then
    log "migration=not-needed (database already at $target)"
    {
      printf 'migration=not-needed\n'
      printf 'mode=alembic-owner-verified\n'
      printf 'owner=%s\n' "$PG_USER"
      printf 'head=%s\n' "$target"
      printf 'at=%s\n' "$(date -Iseconds)"
    } > "$state/migration-result.txt"
    chmod 0600 "$state/migration-result.txt"
    return 0
  fi

  sql_file="$state/migration-$TS.sql"
  apply_file="$state/migration-$TS.apply.sql"
  logfile="$state/migration-$TS.log"
  ( cd "$release/backend" && DATABASE_URL="postgresql+asyncpg:///__offline__" PYTHONDONTWRITEBYTECODE=1 \
      "$release/.venv/bin/alembic" -c alembic.ini upgrade --sql "$current:$target" ) > "$sql_file" 2> "$logfile" \
    || die "alembic offline SQL generation failed; inspect $logfile (contents not printed)"
  chmod 0600 "$sql_file" "$logfile"
  grep -Fq "version_num='$target'" "$sql_file" || die "generated SQL does not set target head"
  sed -E '/^[[:space:]]*BEGIN;[[:space:]]*$/d; /^[[:space:]]*COMMIT;[[:space:]]*$/d' "$sql_file" > "$apply_file"
  [ -s "$apply_file" ] || die "generated SQL is empty after transaction wrapper removal"
  chmod 0600 "$apply_file"

  log "migration owner-apply start owner=$PG_USER db=$DB_NAME"
  if ! sudo -n -u "$PG_USER" "$psql" -X -d "$DB_NAME" -v ON_ERROR_STOP=1 -1 < "$apply_file" >> "$logfile" 2>&1; then
    die "owner apply failed and should have rolled back; inspect $logfile (contents not printed)"
  fi

  current="$(read_current)" || die "cannot verify alembic head after owner apply"
  [ "$current" = "$target" ] || die "post-migration head $current != $target"
  {
    printf 'migration=applied\n'
    printf 'mode=alembic-offline-owner-psql\n'
    printf 'owner=%s\n' "$PG_USER"
    printf 'to=%s\n' "$target"
    printf 'at=%s\n' "$(date -Iseconds)"
  } > "$state/migration-result.txt"
  chmod 0600 "$state/migration-result.txt"
  log "migration=applied head=$target"
}

activate_backend() {
  [ "$#" -eq 5 ] || die "activate-backend expects 5 arguments"
  local version="$1" ts="$2" release="$3" prev="$4" head="$5"
  need_version "$version"
  need_ts "$ts"
  need_abs "$release"
  need_abs "$prev"
  valid_head "$head" || die "invalid alembic head"
  [ -x "$SCRIPT_DIR/activate-backend.sh" ] || die "activate-backend.sh missing next to helper"
  log "activate-backend start release=$release previous=$prev head=$head"
  bash "$SCRIPT_DIR/activate-backend.sh" --alembic-head "$head" "$version" "$ts" "$release" "$prev"
  log "activate-backend=OK"
}

activate_frontend() {
  [ "$#" -eq 5 ] || die "activate-frontend expects 5 arguments"
  local version="$1" ts="$2" dist="$3" prev="$4" manifest="$5"
  need_version "$version"
  need_ts "$ts"
  need_abs "$dist"
  need_abs "$prev"
  need_abs "$manifest"
  [ -f "$manifest" ] || die "frontend manifest missing: $manifest"
  [ -x "$SCRIPT_DIR/activate-frontend.sh" ] || die "activate-frontend.sh missing next to helper"
  log "activate-frontend dry-run"
  bash "$SCRIPT_DIR/activate-frontend.sh" --dry-run --manifest "$manifest" "$version" "$ts" "$dist" "$prev"
  log "activate-frontend apply"
  bash "$SCRIPT_DIR/activate-frontend.sh" --apply --manifest "$manifest" "$version" "$ts" "$dist" "$prev"
  log "activate-frontend=OK"
}

warm_cache() {
  [ "$#" -eq 1 ] || die "warm-cache expects 1 argument"
  local dist="$1"
  need_abs "$dist"
  local host="${WARM_HOST:-study.xiaobocloud.fun}"
  local assets="$dist/assets"
  local ua='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/143.0 Safari/537.36'
  [ -d "$assets" ] || { log "warm-cache skipped: $assets missing"; return 0; }
  command -v curl >/dev/null 2>&1 || { log "warm-cache skipped: curl missing"; return 0; }
  local names ips pairs fails
  names="$(mktemp)"
  pairs="$(mktemp)"
  fails="$(mktemp)"
  find "$assets" -maxdepth 1 -type f -printf '%f\n' | sort > "$names"
  local total
  total="$(wc -l < "$names")"
  if [ "$total" -eq 0 ]; then
    rm -f "$names" "$pairs" "$fails"
    log "warm-cache skipped: no assets"
    return 0
  fi
  ips="$(getent ahostsv4 "$host" 2>/dev/null | awk '{print $1}' | sort -u | head -4)"
  local ip
  : > "$pairs"
  if [ -n "$ips" ]; then
    while IFS= read -r ip; do
      while IFS= read -r name; do printf '%s %s\n' "$ip" "$name"; done < "$names"
    done <<< "$ips" > "$pairs"
  else
    while IFS= read -r name; do printf '%s %s\n' "" "$name"; done < "$names" > "$pairs"
  fi
  local edges
  edges="$(printf '%s\n' "$ips" | grep -c . || true)"
  log "warm-cache start host=$host files=$total edges=$edges"
  xargs -r -P 8 -n 2 sh -c '
    host="$1" ua="$2" out="$3" ip="$4" name="$5"
    if [ -n "$ip" ]; then
      code="$(curl -s -o /dev/null -w "%{http_code}" --max-time 60 --retry 2 --retry-delay 1 \
        --resolve "$host:443:$ip" -A "$ua" "https://$host/assets/$name")"
    else
      code="$(curl -s -o /dev/null -w "%{http_code}" --max-time 60 --retry 2 --retry-delay 1 \
        -A "$ua" "https://$host/assets/$name")"
    fi
    [ "$code" = "200" ] || printf "%s %s\n" "$code" "$name" >> "$out"
  ' _ "$host" "$ua" "$fails" < "$pairs"
  local failed ok hit sample attempt
  failed="$(wc -l < "$fails")"
  ok=$(( (total * (edges > 0 ? edges : 1)) - failed ))
  log "warm-cache fetched=$ok/$(( total * (edges > 0 ? edges : 1) )) failed=$failed"
  if [ -s "$fails" ]; then
    log "warm-cache first failures: $(head -3 "$fails" | tr '\n' ' ')"
  fi
  hit=0
  sample=0
  attempt=0
  while [ "$attempt" -lt 3 ]; do
    attempt=$((attempt + 1))
    hit=0
    sample=0
    while IFS= read -r line && [ "$sample" -lt 3 ]; do
      sample=$((sample + 1))
      if [ "$(curl -sI -o /dev/null --max-time 30 -A "$ua" -w '%header{eo-cache-status}' "https://$host/assets/$line")" = "HIT" ]; then
        hit=$((hit + 1))
      fi
    done < <(head -3 "$names")
    [ "$hit" -eq "$sample" ] && break
    sleep 5
  done
  log "warm-cache sample_hit=$hit/$sample"
  rm -f "$names" "$pairs" "$fails"
  log "warm-cache=OK"
  return 0
}

[ "$#" -ge 1 ] || { usage >&2; exit 2; }
action="$1"
shift

case "$action" in
  -h|--help) usage; exit 0 ;;
  verify-upload) [ "$#" -eq 3 ] || die "verify-upload expects 3 arguments"; require_root; verify_upload "$@" ;;
  backup-backend) [ "$#" -eq 3 ] || die "backup-backend expects 3 arguments"; require_root; backup_backend "$@" ;;
  backup-frontend) [ "$#" -eq 3 ] || die "backup-frontend expects 3 arguments"; require_root; backup_frontend "$@" ;;
  prepare-backend) [ "$#" -eq 4 ] || die "prepare-backend expects 4 arguments"; require_root; prepare_backend "$@" ;;
  prepare-frontend) [ "$#" -eq 4 ] || die "prepare-frontend expects 4 arguments"; require_root; prepare_frontend "$@" ;;
  check-deps) [ "$#" -eq 1 ] || die "check-deps expects 1 argument"; require_root; check_deps "$@" ;;
  alembic-head) [ "$#" -eq 1 ] || die "alembic-head expects 1 argument"; require_root; alembic_head "$@" ;;
  migrate) [ "$#" -eq 4 ] || die "migrate expects 4 arguments"; require_root; migrate "$@" ;;
  activate-backend) [ "$#" -eq 5 ] || die "activate-backend expects 5 arguments"; require_root; activate_backend "$@" ;;
  activate-frontend) [ "$#" -eq 5 ] || die "activate-frontend expects 5 arguments"; require_root; activate_frontend "$@" ;;
  warm-cache) [ "$#" -eq 1 ] || die "warm-cache expects 1 argument"; warm_cache "$@" ;;
  *) die "unknown action: $action" ;;
esac
