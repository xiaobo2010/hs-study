#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

VERSION=""
TS=""
SHA=""
PACKAGE=""
PREV_BACKEND=""
PREV_FRONTEND=""
VENV=""

DEPLOY_STATE_ROOT="${DEPLOY_STATE_ROOT:-/var/backups/hs-study}"
DEPLOY_BACKEND_RELEASES_ROOT="${DEPLOY_BACKEND_RELEASES_ROOT:-/opt/hs-study/releases}"
DEPLOY_FRONTEND_ROOT="${DEPLOY_FRONTEND_ROOT:-/www/study}"
DEPLOY_UPLOAD_ROOT="${DEPLOY_UPLOAD_ROOT:-/var/tmp}"

BACKEND_SSH_HOST="${BACKEND_SSH_HOST:-}"
BACKEND_SSH_USER="${BACKEND_SSH_USER:-}"
BACKEND_SSH_KEY="${BACKEND_SSH_KEY:-}"
BACKEND_KNOWN_HOSTS="${BACKEND_KNOWN_HOSTS:-}"
FRONTEND_SSH_HOST="${FRONTEND_SSH_HOST:-}"
FRONTEND_SSH_USER="${FRONTEND_SSH_USER:-}"
FRONTEND_SSH_KEY="${FRONTEND_SSH_KEY:-}"
FRONTEND_KNOWN_HOSTS="${FRONTEND_KNOWN_HOSTS:-}"

EMPTY_SHA256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

STEP="startup"
BACKEND_ACTIVATE_ATTEMPTED=0
BACKEND_ACTIVATED=0
FRONTEND_ACTIVATE_ATTEMPTED=0
FRONTEND_ACTIVATED=0
TMP=""

log() { printf '[deploy] %s\n' "$*"; }
step() { STEP="$*"; printf '\n[deploy] == %s ==\n' "$*"; }
die() { printf '[deploy] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
usage: deploy-approved.sh --package <dir> --sha <40-hex> --version <x.y.z> --ts <YYYYMMDD-HHMMSS>
                          --prev-backend <abs> --prev-frontend <abs> --venv <abs>
env:   DEPLOY_EVENT DEPLOY_REF DEPLOY_ACTOR DEPLOY_REPOSITORY_OWNER DEPLOY_TRIGGERING_ACTOR GITHUB_SHA
       BACKEND_SSH_HOST BACKEND_SSH_USER BACKEND_SSH_KEY BACKEND_KNOWN_HOSTS
       FRONTEND_SSH_HOST FRONTEND_SSH_USER FRONTEND_SSH_KEY FRONTEND_KNOWN_HOSTS
       DEPLOY_STATE_ROOT DEPLOY_BACKEND_RELEASES_ROOT DEPLOY_FRONTEND_ROOT
       DEPLOY_UPLOAD_ROOT
notes: only workflow_dispatch by the repository owner on refs/heads/main for the exact
       GITHUB_SHA is accepted. SSH keys are read from secrets, written to a private
       temporary file, never printed and removed on exit.
USAGE
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --package) [ "$#" -ge 2 ] || die "--package requires a value"; PACKAGE="$2"; shift 2 ;;
    --sha) [ "$#" -ge 2 ] || die "--sha requires a value"; SHA="$2"; shift 2 ;;
    --version) [ "$#" -ge 2 ] || die "--version requires a value"; VERSION="$2"; shift 2 ;;
    --ts) [ "$#" -ge 2 ] || die "--ts requires a value"; TS="$2"; shift 2 ;;
    --prev-backend) [ "$#" -ge 2 ] || die "--prev-backend requires a value"; PREV_BACKEND="$2"; shift 2 ;;
    --prev-frontend) [ "$#" -ge 2 ] || die "--prev-frontend requires a value"; PREV_FRONTEND="$2"; shift 2 ;;
    --venv) [ "$#" -ge 2 ] || die "--venv requires a value"; VENV="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

[ -n "$PACKAGE" ] || { usage >&2; die "--package is required"; }
[ -n "$SHA" ] || { usage >&2; die "--sha is required"; }
[ -n "$VERSION" ] || { usage >&2; die "--version is required"; }
[ -n "$TS" ] || { usage >&2; die "--ts is required"; }
[ -n "$PREV_BACKEND" ] || { usage >&2; die "--prev-backend is required"; }
[ -n "$PREV_FRONTEND" ] || { usage >&2; die "--prev-frontend is required"; }
[ -n "$VENV" ] || { usage >&2; die "--venv is required"; }

valid_abs() {
  local p="$1"
  [ -n "$p" ] || return 1
  [[ "$p" = /* ]] || return 1
  [[ "$p" =~ ^/[A-Za-z0-9._/-]+$ ]] || return 1
  case "$p" in *..*) return 1 ;; esac
  [ "$p" != "/" ]
}

valid_host() { [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]]; }
valid_user() { [[ "$1" =~ ^[A-Za-z_][A-Za-z0-9_-]*$ ]]; }

[[ "$SHA" =~ ^[0-9a-f]{40}$ ]] || die "confirm_sha must be a full lowercase 40-hex SHA"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "invalid version: $VERSION"
[[ "$TS" =~ ^[0-9]{8}-[0-9]{6}$ ]] || die "invalid timestamp: $TS"
valid_abs "$PREV_BACKEND" || die "unsafe previous backend path: $PREV_BACKEND"
valid_abs "$PREV_FRONTEND" || die "unsafe previous frontend path: $PREV_FRONTEND"
valid_abs "$VENV" || die "unsafe venv path: $VENV"
valid_abs "$DEPLOY_STATE_ROOT" || die "unsafe state root: $DEPLOY_STATE_ROOT"
valid_abs "$DEPLOY_BACKEND_RELEASES_ROOT" || die "unsafe backend releases root"
valid_abs "$DEPLOY_FRONTEND_ROOT" || die "unsafe frontend root"
valid_abs "$DEPLOY_UPLOAD_ROOT" || die "unsafe upload root"

require_approval() {
  [ "${DEPLOY_EVENT:-}" = "workflow_dispatch" ] || die "deployment requires workflow_dispatch"
  [ "${DEPLOY_REF:-}" = "refs/heads/main" ] || die "deployment requires refs/heads/main"
  [ -n "${DEPLOY_ACTOR:-}" ] || die "DEPLOY_ACTOR is missing"
  [ -n "${DEPLOY_REPOSITORY_OWNER:-}" ] || die "DEPLOY_REPOSITORY_OWNER is missing"
  [ "$DEPLOY_ACTOR" = "$DEPLOY_REPOSITORY_OWNER" ] || die "actor is not the repository owner"
  [ -n "${DEPLOY_TRIGGERING_ACTOR:-}" ] || die "DEPLOY_TRIGGERING_ACTOR is missing"
  [ "$DEPLOY_TRIGGERING_ACTOR" = "$DEPLOY_REPOSITORY_OWNER" ] || die "triggering actor is not the repository owner"
  [ -n "${GITHUB_SHA:-}" ] || die "GITHUB_SHA is missing"
  [ "$SHA" = "$GITHUB_SHA" ] || die "approved SHA $SHA != event SHA $GITHUB_SHA"
  if [ -n "${DEPLOY_CONFIRM_SHA:-}" ] && [ "$DEPLOY_CONFIRM_SHA" != "$SHA" ]; then
    die "confirm_sha input does not match approved SHA"
  fi
}

TMP="$(mktemp -d "${RUNNER_TEMP:-/tmp}/hs-deploy-XXXXXX")"

on_exit() {
  local rc=$?
  set +e
  trap - EXIT
  [ -n "$TMP" ] && [ -d "$TMP" ] && rm -rf -- "$TMP"
  if [ "$rc" -ne 0 ]; then
    printf '\n[deploy] FAILED step=%s rc=%s\n' "$STEP" "$rc" >&2
    printf '[deploy] backend_activate_attempted=%s backend_activated=%s frontend_activate_attempted=%s frontend_activated=%s\n' \
      "$BACKEND_ACTIVATE_ATTEMPTED" "$BACKEND_ACTIVATED" "$FRONTEND_ACTIVATE_ATTEMPTED" "$FRONTEND_ACTIVATED" >&2
    printf '[deploy] no cross-machine rollback and no database transaction rollback was attempted\n' >&2
    if [ "$BACKEND_ACTIVATED" = 1 ]; then
      printf '[deploy] backend serves the new release; rollback: sudo bash %s/scripts/rollback-backend.sh %s %s\n' \
        "$STATE_ROOT_BACKEND/$VERSION-$TS" "$VERSION" "$TS" >&2
    elif [ "$BACKEND_ACTIVATE_ATTEMPTED" = 1 ]; then
      printf '[deploy] backend activation failed; activate-backend.sh restores and verifies the previous drop-in on failure\n' >&2
    else
      printf '[deploy] backend activation was not attempted; the live backend remains on the previous release\n' >&2
    fi
    if [ "$FRONTEND_ACTIVATED" = 1 ]; then
      printf '[deploy] frontend serves the new release; rollback: sudo bash %s/scripts/rollback-frontend.sh %s %s\n' \
        "$STATE_ROOT_FRONTEND/$VERSION-$TS" "$VERSION" "$TS" >&2
    elif [ "$FRONTEND_ACTIVATE_ATTEMPTED" = 1 ]; then
      printf '[deploy] frontend activation failed; activate-frontend.sh restores and verifies the previous nginx config on failure\n' >&2
    else
      printf '[deploy] frontend activation was not attempted; the live nginx root remains on the previous release\n' >&2
    fi
    printf '[deploy] migrations are forward-only; restoring the verified dump is a separate manual recovery decision\n' >&2
    printf '[deploy] remote evidence remains under %s on each host\n' "$DEPLOY_UPLOAD_ROOT/hs-deploy-$VERSION-$TS-${SHA:0:12}" >&2
  fi
  exit "$rc"
}
trap on_exit EXIT

require_approval

for c in ssh scp sha256sum sed awk grep mktemp; do
  command -v "$c" >/dev/null || die "missing required command: $c"
done

[ -d "$PACKAGE" ] || die "package dir missing: $PACKAGE"
PACKAGE="$(cd "$PACKAGE" && pwd)"
for f in SOURCE.txt PACKAGE.txt SHA256SUMS dist-files.SHA256SUMS \
  "backend-$VERSION-source.tar.gz" "data-seeds-$VERSION.tar.gz" "frontend-$VERSION-dist.tar.gz"; do
  [ -f "$PACKAGE/$f" ] || die "missing $PACKAGE/$f"
done

source_value() { sed -n "s/^$1=//p" "$PACKAGE/SOURCE.txt" | tail -1; }

[ "$(source_value package)" = "hs-study" ] || die "SOURCE.txt package is not hs-study"
[ "$(source_value version)" = "$VERSION" ] || die "SOURCE.txt version does not match $VERSION"
[ "$(source_value ts)" = "$TS" ] || die "SOURCE.txt timestamp does not match $TS"
[ "$(source_value git_head)" = "$SHA" ] || die "SOURCE.txt git_head does not match approved SHA"
[ "$(source_value dirty_files)" = "0" ] || die "package provenance is dirty (dirty_files != 0)"
[ "$(source_value status_hash)" = "$EMPTY_SHA256" ] || die "package status_hash is not the clean-tree hash"
[ "$(source_value worktree_diff_hash)" = "$EMPTY_SHA256" ] || die "package worktree_diff_hash is not the clean-tree hash"
( cd "$PACKAGE" && sha256sum -c SHA256SUMS --quiet ) || die "package checksum verification failed"

require_remote_config() {
  local name value
  for name in BACKEND_SSH_HOST BACKEND_SSH_USER BACKEND_SSH_KEY BACKEND_KNOWN_HOSTS \
    FRONTEND_SSH_HOST FRONTEND_SSH_USER FRONTEND_SSH_KEY FRONTEND_KNOWN_HOSTS; do
    value="${!name:-}"
    [ -n "$value" ] || die "missing required setting: $name"
  done
  valid_host "$BACKEND_SSH_HOST" || die "invalid backend SSH host"
  valid_host "$FRONTEND_SSH_HOST" || die "invalid frontend SSH host"
  valid_user "$BACKEND_SSH_USER" || die "invalid backend SSH user"
  valid_user "$FRONTEND_SSH_USER" || die "invalid frontend SSH user"
}

require_remote_config

CO_LOCATED=0
[ "$BACKEND_SSH_HOST" = "$FRONTEND_SSH_HOST" ] && CO_LOCATED=1
if [ "$CO_LOCATED" = 1 ]; then
  STATE_ROOT_BACKEND="$DEPLOY_STATE_ROOT/backend"
  STATE_ROOT_FRONTEND="$DEPLOY_STATE_ROOT/frontend"
else
  STATE_ROOT_BACKEND="$DEPLOY_STATE_ROOT"
  STATE_ROOT_FRONTEND="$DEPLOY_STATE_ROOT"
fi

BACKEND_KEY_FILE="$TMP/backend_key"
FRONTEND_KEY_FILE="$TMP/frontend_key"
BACKEND_KNOWN_HOSTS_FILE="$TMP/backend_known_hosts"
FRONTEND_KNOWN_HOSTS_FILE="$TMP/frontend_known_hosts"
printf '%s\n' "$BACKEND_SSH_KEY" > "$BACKEND_KEY_FILE"
printf '%s\n' "$FRONTEND_SSH_KEY" > "$FRONTEND_KEY_FILE"
printf '%s\n' "$BACKEND_KNOWN_HOSTS" > "$BACKEND_KNOWN_HOSTS_FILE"
printf '%s\n' "$FRONTEND_KNOWN_HOSTS" > "$FRONTEND_KNOWN_HOSTS_FILE"
chmod 0600 "$BACKEND_KEY_FILE" "$FRONTEND_KEY_FILE" "$BACKEND_KNOWN_HOSTS_FILE" "$FRONTEND_KNOWN_HOSTS_FILE"

ssh_exec() {
  local host="$1" user="$2" key="$3" kh="$4"
  shift 4
  local cmd="" arg quoted
  for arg in "$@"; do
    printf -v quoted '%q' "$arg"
    cmd+="$quoted "
  done
  ssh -i "$key" \
    -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile="$kh" -o GlobalKnownHostsFile=/dev/null \
    -o ConnectTimeout=20 -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
    -- "$user@$host" "$cmd"
}

scp_exec() {
  local host="$1" user="$2" key="$3" kh="$4"
  shift 4
  scp -q -i "$key" \
    -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile="$kh" -o GlobalKnownHostsFile=/dev/null \
    "$@"
}

backend_ssh() { ssh_exec "$BACKEND_SSH_HOST" "$BACKEND_SSH_USER" "$BACKEND_KEY_FILE" "$BACKEND_KNOWN_HOSTS_FILE" "$@"; }
frontend_ssh() { ssh_exec "$FRONTEND_SSH_HOST" "$FRONTEND_SSH_USER" "$FRONTEND_KEY_FILE" "$FRONTEND_KNOWN_HOSTS_FILE" "$@"; }
scp_backend() { scp_exec "$BACKEND_SSH_HOST" "$BACKEND_SSH_USER" "$BACKEND_KEY_FILE" "$BACKEND_KNOWN_HOSTS_FILE" "$@"; }
scp_frontend() { scp_exec "$FRONTEND_SSH_HOST" "$FRONTEND_SSH_USER" "$FRONTEND_KEY_FILE" "$FRONTEND_KNOWN_HOSTS_FILE" "$@"; }

SLUG="${SHA:0:12}"
REMOTE_RUN="$DEPLOY_UPLOAD_ROOT/hs-deploy-$VERSION-$TS-$SLUG"
REMOTE_PKG="$REMOTE_RUN/package"
REMOTE_SCRIPTS="$REMOTE_RUN/scripts"
BACKEND_RELEASE="$DEPLOY_BACKEND_RELEASES_ROOT/$VERSION-$TS"
FRONTEND_PREPARED="$DEPLOY_FRONTEND_ROOT/prepared/$VERSION-$TS/dist"
STATE_PATH="$STATE_ROOT_BACKEND/$VERSION-$TS"
FRONTEND_STATE_PATH="$STATE_ROOT_FRONTEND/$VERSION-$TS"

for p in "$REMOTE_RUN" "$REMOTE_PKG" "$REMOTE_SCRIPTS" "$BACKEND_RELEASE" "$FRONTEND_PREPARED" "$STATE_PATH" "$FRONTEND_STATE_PATH"; do
  valid_abs "$p" || die "unsafe derived remote path: $p"
done

backend_remote() { backend_ssh sudo -n env "HS_STATE_ROOT=$STATE_ROOT_BACKEND" bash "$REMOTE_SCRIPTS/deploy-remote.sh" "$@"; }
frontend_remote() { frontend_ssh sudo -n env "HS_STATE_ROOT=$STATE_ROOT_FRONTEND" bash "$REMOTE_SCRIPTS/deploy-remote.sh" "$@"; }

upload_to() {
  local label="$1" host="$2" user="$3" key="$4" kh="$5" run="$6" pkg="$7" scripts="$8"
  local -a script_files
  log "upload $label -> $host:$run"
  ssh_exec "$host" "$user" "$key" "$kh" mkdir -p -m 0700 "$run"
  ssh_exec "$host" "$user" "$key" "$kh" mkdir -p -m 0700 "$pkg" "$scripts"
  scp_exec "$host" "$user" "$key" "$kh" -r "$PACKAGE/." "$user@$host:$pkg/"
  script_files=("$SCRIPT_DIR"/*.sh)
  scp_exec "$host" "$user" "$key" "$kh" "${script_files[@]}" "$user@$host:$scripts/"
  ssh_exec "$host" "$user" "$key" "$kh" sudo -n chown -R root:root "$run"
  ssh_exec "$host" "$user" "$key" "$kh" sudo -n find "$scripts" -type f -name '*.sh' -exec chmod 0755 {} +
}

step "upload package and scripts"
upload_to backend "$BACKEND_SSH_HOST" "$BACKEND_SSH_USER" "$BACKEND_KEY_FILE" "$BACKEND_KNOWN_HOSTS_FILE" "$REMOTE_RUN" "$REMOTE_PKG" "$REMOTE_SCRIPTS"
if [ "$CO_LOCATED" = 1 ]; then
  log "co-located frontend on $FRONTEND_SSH_HOST: reusing uploaded package"
else
  upload_to frontend "$FRONTEND_SSH_HOST" "$FRONTEND_SSH_USER" "$FRONTEND_KEY_FILE" "$FRONTEND_KNOWN_HOSTS_FILE" "$REMOTE_RUN" "$REMOTE_PKG" "$REMOTE_SCRIPTS"
fi

step "verify uploaded package on both hosts"
backend_remote verify-upload "$REMOTE_PKG" "$VERSION" "$TS"
frontend_remote verify-upload "$REMOTE_PKG" "$VERSION" "$TS"

step "backup both hosts"
backend_remote backup-backend "$VERSION" "$TS" "$PREV_BACKEND"
frontend_remote backup-frontend "$VERSION" "$TS" "$PREV_FRONTEND"

step "prepare backend release and isolated staging"
backend_remote prepare-backend "$VERSION" "$TS" "$REMOTE_PKG" "$VENV"

step "prepare frontend staging and prepared release"
frontend_remote prepare-frontend "$VERSION" "$TS" "$REMOTE_PKG" "$PREV_FRONTEND"

step "audit backend venv dependencies"
backend_remote check-deps "$BACKEND_RELEASE"

step "resolve target alembic head"
HEAD_OUT="$(backend_remote alembic-head "$BACKEND_RELEASE")"
TARGET_HEAD="$(printf '%s\n' "$HEAD_OUT" | sed -n 's/^target_alembic_head=//p' | tail -1)"
[[ "$TARGET_HEAD" =~ ^[0-9a-f]{8,40}$ ]] || die "could not parse target alembic head from backend"
log "target_alembic_head=$TARGET_HEAD"

step "migrate production database if needed"
backend_remote migrate "$VERSION" "$TS" "$BACKEND_RELEASE" "$TARGET_HEAD"

step "activate backend"
BACKEND_ACTIVATE_ATTEMPTED=1
backend_remote activate-backend "$VERSION" "$TS" "$BACKEND_RELEASE" "$PREV_BACKEND" "$TARGET_HEAD"
BACKEND_ACTIVATED=1

step "activate frontend"
FRONTEND_ACTIVATE_ATTEMPTED=1
frontend_remote activate-frontend "$VERSION" "$TS" "$FRONTEND_PREPARED" "$PREV_FRONTEND" "$REMOTE_PKG/dist-files.SHA256SUMS"
FRONTEND_ACTIVATED=1

step "warm CDN cache"
if frontend_remote warm-cache "$FRONTEND_PREPARED"; then
  log "cache warm completed"
else
  log "cache warm skipped (non-fatal): first visitors per edge node will populate /assets/"
fi

log "DEPLOY OK version=$VERSION ts=$TS sha=$SHA"
log "backend release: $BACKEND_RELEASE"
log "frontend root:   $FRONTEND_PREPARED"
log "backup state:    $STATE_PATH"
log "backend rollback:  sudo HS_STATE_ROOT=$STATE_ROOT_BACKEND bash $STATE_PATH/scripts/rollback-backend.sh $VERSION $TS"
log "frontend rollback: sudo HS_STATE_ROOT=$STATE_ROOT_FRONTEND bash $FRONTEND_STATE_PATH/scripts/rollback-frontend.sh $VERSION $TS"
log "database: migrations are forward-only; the verified dump is the recovery point"
