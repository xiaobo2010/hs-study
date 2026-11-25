#!/usr/bin/env bash
set -Eeuo pipefail

APPLY=0
SERVICE_USER="${HS_SERVICE_USER:-hs-study}"
PORT="${HS_STAGE_PORT:-8339}"
RETRIES="${HS_STAGE_RETRIES:-30}"
RETRY_SLEEP="${HS_STAGE_RETRY_SLEEP:-1}"
MIN_PATHS="${HS_STAGE_MIN_PATHS:-1}"
TMP_ROOT="${HS_STAGE_TMP_ROOT:-/tmp}"
KEEP_TMP="${HS_STAGE_KEEP_TMP:-0}"
VERSION=""
RELEASE=""
TMP=""
LOG=""
STAGE_PID=""

log() { printf '[stage-backend] %s\n' "$*"; }
die() { printf '[stage-backend] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'USAGE'
usage: staging-backend.sh [--dry-run|--apply] [--port <n|auto>] <version> <release-dir>
env:   HS_STAGE_PORT HS_STAGE_RETRIES HS_STAGE_RETRY_SLEEP HS_STAGE_MIN_PATHS
       HS_STAGE_TMP_ROOT HS_STAGE_KEEP_TMP HS_SERVICE_USER
notes: --apply starts the prepared release with an isolated temporary SQLite database
       under a private temp dir, waits for /healthz, checks /openapi.json version and
       path count, then stops the process and removes the temp dir. It uses env -i with
       an explicit allowlist: no production env file, no inherited secrets, no AI calls.
USAGE
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --apply) APPLY=1; shift ;;
    --dry-run) APPLY=0; shift ;;
    --port) [ "$#" -ge 2 ] || die "--port requires a value"; PORT="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    -*) die "unknown flag: $1" ;;
    *) break ;;
  esac
done

[ "$#" -eq 2 ] || { usage >&2; die "expected 2 arguments, got $#"; }
VERSION="$1"
RELEASE="${2%/}"

[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "invalid version '$VERSION'"
[[ "$PORT" =~ ^([0-9]+|auto)$ ]] || die "invalid port '$PORT'"
[[ "$RETRIES" =~ ^[0-9]+$ ]] || die "invalid HS_STAGE_RETRIES '$RETRIES'"
[[ "$RETRY_SLEEP" =~ ^[0-9]+$ ]] || die "invalid HS_STAGE_RETRY_SLEEP '$RETRY_SLEEP'"
[[ "$MIN_PATHS" =~ ^[0-9]+$ ]] || die "invalid HS_STAGE_MIN_PATHS '$MIN_PATHS'"
[[ "$TMP_ROOT" = /* ]] || die "HS_STAGE_TMP_ROOT must be an absolute path"
[[ "$RELEASE" = /* ]] || die "release dir must be an absolute path"
[ -d "$RELEASE" ] || die "release dir missing: $RELEASE"
[ ! -L "$RELEASE" ] || die "release dir must not be a symlink: $RELEASE"
[ -f "$RELEASE/backend/app/main.py" ] || die "missing $RELEASE/backend/app/main.py"
[ -x "$RELEASE/.venv/bin/uvicorn" ] || die "missing executable $RELEASE/.venv/bin/uvicorn"
[ -x "$RELEASE/.venv/bin/python" ] || die "missing executable $RELEASE/.venv/bin/python"

release_version="$(sed -n 's/.*version="\([0-9][0-9.]*\)".*/\1/p' "$RELEASE/backend/app/main.py" | tail -1)"
[ "$release_version" = "$VERSION" ] || die "release app version '$release_version' != $VERSION"

if [ "$APPLY" != 1 ]; then
  log "dry-run: version=$VERSION release=$RELEASE"
  log "dry-run: would run $RELEASE/.venv/bin/uvicorn from $RELEASE/backend on 127.0.0.1:$PORT"
  log "dry-run: env allowlist via env -i: temporary SQLite, SCHEMA_AUTO_CREATE=true, REDIS_URL=, COOKIE_SECURE=false"
  log "dry-run: would require /healthz status=ok, /openapi.json version=$VERSION and at least $MIN_PATHS path(s)"
  log "dry-run: would stop the temporary process and remove its temp dir"
  log "dry-run: no production env file, inherited secrets, service restart, nginx or AI upstream call"
  exit 0
fi

need() { command -v "$1" >/dev/null || die "missing required command: $1"; }
for c in curl python3 setsid mktemp seq tail install; do need "$c"; done
if [ "$(id -u)" -eq 0 ]; then
  need runuser
  id "$SERVICE_USER" >/dev/null 2>&1 || die "service user missing: $SERVICE_USER"
fi

if [ "$PORT" = "auto" ]; then
  PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')"
fi
[[ "$PORT" =~ ^[0-9]+$ ]] || die "cannot resolve a free port"

port_free() {
  python3 - "$1" <<'PY'
import socket, sys
sock = socket.socket()
try:
    sock.bind(("127.0.0.1", int(sys.argv[1])))
except OSError:
    sys.exit(1)
finally:
    sock.close()
PY
}
port_free "$PORT" || die "port 127.0.0.1:$PORT is already in use (set HS_STAGE_PORT=auto or another port)"

[ -d "$TMP_ROOT" ] || install -d -m 0711 "$TMP_ROOT"
if [ "$(id -u)" -eq 0 ]; then
  runuser -u "$SERVICE_USER" -- test -x "$TMP_ROOT" || die "HS_STAGE_TMP_ROOT is not traversable by $SERVICE_USER: $TMP_ROOT"
fi
TMP="$(mktemp -d "$TMP_ROOT/hs-stage-XXXXXX")"
LOG="$TMP/uvicorn.log"
install -d -m 0700 "$TMP/home" "$TMP/uploads"
chmod 0700 "$TMP"
if [ "$(id -u)" -eq 0 ]; then
  chown -R "$SERVICE_USER" "$TMP"
fi

stop_temp() {
  [ -n "$STAGE_PID" ] || return 0
  local i
  kill -TERM -- "-$STAGE_PID" 2>/dev/null || kill -TERM "$STAGE_PID" 2>/dev/null || true
  for i in $(seq 1 25); do
    kill -0 "$STAGE_PID" 2>/dev/null || break
    sleep 0.2
  done
  kill -KILL -- "-$STAGE_PID" 2>/dev/null || kill -KILL "$STAGE_PID" 2>/dev/null || true
  wait "$STAGE_PID" 2>/dev/null || true
  STAGE_PID=""
}

cleanup() {
  local rc=$?
  set +e
  trap - EXIT INT TERM
  if [ -n "$STAGE_PID" ]; then
    stop_temp
    log "temp_process=stopped"
  fi
  if [ -n "$TMP" ]; then
    if [ "$KEEP_TMP" = "1" ]; then
      log "temp_files kept: $TMP"
    else
      case "$TMP" in
        "$TMP_ROOT"/hs-stage-*) rm -rf -- "$TMP" ;;
      esac
    fi
  fi
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

HEALTH_URL="http://127.0.0.1:$PORT/healthz"
OPENAPI_URL="http://127.0.0.1:$PORT/openapi.json"
RUN_ENV=(env -i "PATH=$PATH" "HOME=$TMP/home" "TMPDIR=$TMP" "LANG=C.UTF-8" \
  "PYTHONDONTWRITEBYTECODE=1" "PYTHONUNBUFFERED=1" \
  "DATABASE_URL=sqlite+aiosqlite:///$TMP/stage.db" "SCHEMA_AUTO_CREATE=true" \
  "REDIS_URL=" "COOKIE_SECURE=false" "TRUSTED_HEADER=false" \
  "APP_PORT=$PORT" "STORAGE_DIR=$TMP/uploads")

log "starting isolated backend on 127.0.0.1:$PORT (temp SQLite)"
(
  cd "$RELEASE/backend"
  if [ "$(id -u)" -eq 0 ]; then
    exec setsid runuser -u "$SERVICE_USER" -- "${RUN_ENV[@]}" "$RELEASE/.venv/bin/uvicorn" \
      app.main:app --host 127.0.0.1 --port "$PORT"
  else
    exec setsid "${RUN_ENV[@]}" "$RELEASE/.venv/bin/uvicorn" \
      app.main:app --host 127.0.0.1 --port "$PORT"
  fi
) >"$LOG" 2>&1 &
STAGE_PID=$!

READY=0
health_body=""
for _ in $(seq 1 "$RETRIES"); do
  if ! kill -0 "$STAGE_PID" 2>/dev/null; then
    log "staging process exited before health check"
    tail -n 40 "$LOG" >&2 || true
    die "isolated backend start failed"
  fi
  health_body="$(curl -fsS -m 2 "$HEALTH_URL" 2>/dev/null || true)"
  if grep -Eq '"status":[[:space:]]*"ok"' <<<"$health_body"; then
    READY=1
    break
  fi
  sleep "$RETRY_SLEEP"
done
if [ "$READY" != "1" ]; then
  tail -n 40 "$LOG" >&2 || true
  die "health check failed at $HEALTH_URL after ${RETRIES}s"
fi

printf '%s' "$health_body" > "$TMP/health.json"
python3 - "$TMP/health.json" "$PORT" <<'PY' || die "health payload validation failed"
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
if data.get("status") != "ok":
    raise SystemExit(f"unexpected health status: {data!r}")
if int(data.get("port", -1)) != int(sys.argv[2]):
    raise SystemExit(f"health port mismatch: {data!r}")
PY

curl -fsS -m 5 "$OPENAPI_URL" -o "$TMP/openapi.json" || die "cannot read $OPENAPI_URL"
path_count="$(python3 - "$TMP/openapi.json" "$VERSION" "$MIN_PATHS" <<'PY'
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
version = data.get("info", {}).get("version")
if version != sys.argv[2]:
    raise SystemExit(f"openapi version {version!r} != {sys.argv[2]!r}")
paths = data.get("paths") or {}
if len(paths) < int(sys.argv[3]):
    raise SystemExit(f"openapi paths {len(paths)} < {sys.argv[3]}")
print(len(paths))
PY
)" || die "openapi validation failed"

log "health=ok port=$PORT"
log "openapi_version=$VERSION paths=$path_count"
log "database=$TMP/stage.db (temporary sqlite, SCHEMA_AUTO_CREATE=true)"
log "env_isolation=env -i allowlist; production env, .env files and AI keys not read"
stop_temp
log "temp_process=stopped"
log "PASS staging-backend $VERSION"
