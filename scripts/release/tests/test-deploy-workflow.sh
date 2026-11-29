#!/usr/bin/env bash
set -Eeuo pipefail

REL="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO="$(cd "$REL/../.." && pwd)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/hs-deploy-tests-XXXXXX")"
PASS=0
FAIL=0
EMPTY_SHA256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
VERSION="0.2.0"
TS="20260101-000000"
SHA="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
BAD_SHA="bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
PREV_BACKEND="/opt/hs-study/releases/0.2.0-20261127-234553"
PREV_FRONTEND="/www/study/prepared/0.2.0-20261127-234553/dist"
VENV="/opt/hs-study/releases/0.1.3-20261122-092253/.venv"
FAKE_FAIL_PREPARE=0
FAKE_FAIL_MIGRATE=0

cleanup() { rm -rf -- "$WORK"; }
trap cleanup EXIT

pass() { PASS=$((PASS + 1)); printf 'ok - %s\n' "$1"; }
fail() { FAIL=$((FAIL + 1)); printf 'not ok - %s\n' "$1" >&2; }

check() {
  local desc="$1"
  shift
  if "$@" >/dev/null 2>&1; then pass "$desc"; else fail "$desc"; fi
}

check_contains() {
  local desc="$1" pattern="$2" file="$3"
  if grep -Fq -- "$pattern" "$file"; then pass "$desc"; else fail "$desc"; fi
}

check_absent() {
  local desc="$1" pattern="$2" file="$3"
  if grep -Fq -- "$pattern" "$file"; then fail "$desc"; else pass "$desc"; fi
}

check_order() {
  local desc="$1" first="$2" second="$3" file="$4"
  local a b
  a="$(grep -nF -- "$first" "$file" | head -1 | cut -d: -f1 || true)"
  b="$(grep -nF -- "$second" "$file" | head -1 | cut -d: -f1 || true)"
  if [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ]; then pass "$desc"; else fail "$desc"; fi
}

mkdir -p "$WORK/bin"

cat > "$WORK/bin/ssh" <<'FAKE'
#!/usr/bin/env bash
printf 'ssh' >> "$FAKE_LOG"
for arg in "$@"; do printf ' %q' "$arg" >> "$FAKE_LOG"; done
printf '\n' >> "$FAKE_LOG"

dest_seen=0
prev=""
remote_cmd=""
for arg in "$@"; do
  if [ "$dest_seen" = 1 ]; then
    if [ -n "$remote_cmd" ]; then
      printf 'fake ssh: extra remote argv after command\n' >&2
      exit 64
    fi
    remote_cmd="$arg"
  elif [ "$arg" = "--" ]; then
    prev="--"
  elif [[ "$arg" == *@* && "$arg" != -* ]]; then
    if [ "$prev" != "--" ]; then
      printf 'fake ssh: destination is not preceded by --\n' >&2
      exit 64
    fi
    dest_seen=1
    prev="$arg"
  else
    prev="$arg"
  fi
done

[ "$dest_seen" = 1 ] || { printf 'fake ssh: no destination\n' >&2; exit 64; }
[ -n "$remote_cmd" ] || { printf 'fake ssh: no remote command\n' >&2; exit 64; }
case "$remote_cmd" in
  --*) printf 'fake ssh: remote command starts with --\n' >&2; exit 64 ;;
esac
printf 'REMOTE %s\n' "$remote_cmd" >> "$FAKE_LOG"

case "$remote_cmd" in
  *prepare-backend*)
    if [ "${FAKE_FAIL_PREPARE:-0}" = 1 ]; then exit 7; fi
    ;;
  *migrate*)
    if [ "${FAKE_FAIL_MIGRATE:-0}" = 1 ]; then exit 9; fi
    ;;
  *alembic-head*)
    printf 'target_alembic_head=c9d1e5a7b3f2\n'
    ;;
esac
exit 0
FAKE
chmod +x "$WORK/bin/ssh"

cat > "$WORK/bin/scp" <<'FAKE'
#!/usr/bin/env bash
printf 'scp' >> "$FAKE_LOG"
for arg in "$@"; do printf ' %q' "$arg" >> "$FAKE_LOG"; done
printf '\n' >> "$FAKE_LOG"
exit 0
FAKE
chmod +x "$WORK/bin/scp"

make_package() {
  local dir="$1" sha="$2" dirty="$3" status_hash="$4"
  mkdir -p "$dir/dist"
  printf 'backend\n' > "$dir/backend-$VERSION-source.tar.gz"
  printf 'seeds\n' > "$dir/data-seeds-$VERSION.tar.gz"
  printf 'frontend\n' > "$dir/frontend-$VERSION-dist.tar.gz"
  printf 'index\n' > "$dir/dist/index.html"
  ( cd "$dir" && sha256sum "backend-$VERSION-source.tar.gz" "data-seeds-$VERSION.tar.gz" "frontend-$VERSION-dist.tar.gz" > SHA256SUMS )
  ( cd "$dir/dist" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum ) > "$dir/dist-files.SHA256SUMS"
  printf 'dist_files=1\nseed_files=1\nindex_html_sha256=fixture\nsw_sha256=fixture\n' > "$dir/PACKAGE.txt"
  {
    printf 'package=hs-study\n'
    printf 'version=%s\n' "$VERSION"
    printf 'ts=%s\n' "$TS"
    printf 'git_head=%s\n' "$sha"
    printf 'git_branch=main\n'
    printf 'dirty_files=%s\n' "$dirty"
    printf 'status_hash=%s\n' "$status_hash"
    printf 'worktree_diff_hash=%s\n' "$EMPTY_SHA256"
    printf 'packaged_at=2026-01-01T00:00:00+00:00\n'
  } > "$dir/SOURCE.txt"
}

PKG="$WORK/pkg"
make_package "$PKG" "$SHA" 0 "$EMPTY_SHA256"

run_case() {
  local log="$1" event="$2" ref="$3" actor="$4" owner="$5" trig="$6" sha="$7" pkg="$8" prevb="$9" prevf="${10}" venv="${11}"
  : > "$log"
  env -i \
    PATH="$WORK/bin:$PATH" \
    HOME="$WORK" \
    FAKE_LOG="$log" \
    FAKE_FAIL_PREPARE="$FAKE_FAIL_PREPARE" \
    FAKE_FAIL_MIGRATE="$FAKE_FAIL_MIGRATE" \
    DEPLOY_EVENT="$event" \
    DEPLOY_REF="$ref" \
    DEPLOY_ACTOR="$actor" \
    DEPLOY_REPOSITORY_OWNER="$owner" \
    DEPLOY_TRIGGERING_ACTOR="$trig" \
    GITHUB_SHA="$SHA" \
    BACKEND_SSH_HOST="backend.example" \
    BACKEND_SSH_USER="deploy" \
    BACKEND_SSH_KEY="test-backend-key-content" \
    BACKEND_KNOWN_HOSTS="backend.example ssh-ed25519 AAAA" \
    FRONTEND_SSH_HOST="frontend.example" \
    FRONTEND_SSH_USER="deploy" \
    FRONTEND_SSH_KEY="test-frontend-key-content" \
    FRONTEND_KNOWN_HOSTS="frontend.example ssh-ed25519 AAAA" \
    DEPLOY_UPLOAD_ROOT="$WORK/remote" \
    bash "$REL/deploy-approved.sh" \
      --package "$pkg" \
      --sha "$sha" \
      --version "$VERSION" \
      --ts "$TS" \
      --prev-backend "$prevb" \
      --prev-frontend "$prevf" \
      --venv "$venv"
}

run_default() {
  local log="$1" out="$2"
  run_case "$log" workflow_dispatch refs/heads/main owner owner owner "$SHA" "$PKG" "$PREV_BACKEND" "$PREV_FRONTEND" "$VENV" > "$out" 2>&1
}

check "deploy-approved.sh parses" bash -n "$REL/deploy-approved.sh"
check "deploy-remote.sh parses" bash -n "$REL/deploy-remote.sh"
check "test harness parses" bash -n "$REL/tests/test-deploy-workflow.sh"

WF="$REPO/.github/workflows/deploy.yml"
DOC="$REPO/docs/DEPLOY_CI.md"
check "deploy workflow exists" test -f "$WF"
check "deploy docs exist" test -f "$DOC"

check_contains "workflow is manual dispatch only" "workflow_dispatch:" "$WF"
check_absent "workflow has no pull_request trigger" "pull_request" "$WF"
check_absent "workflow has no push trigger" "push:" "$WF"
check_contains "workflow checks actor owner" "github.actor == github.repository_owner" "$WF"
check_contains "workflow checks triggering actor owner" "github.triggering_actor == github.repository_owner" "$WF"
check_contains "workflow keeps production concurrency" "cancel-in-progress: false" "$WF"
check_contains "workflow requests actions read" "actions: read" "$WF"
check_contains "workflow requires backend CI job" "Backend (Python 3.12)" "$WF"
check_contains "workflow requires frontend CI job" "Frontend (Node 22 + pnpm)" "$WF"
check_contains "workflow requires deployment contract job" "Deployment approval contract" "$WF"
check_contains "workflow checks out exact SHA" "ref: \${{ github.sha }}" "$WF"
check_contains "workflow binds the production environment" "environment: production" "$WF"
check_contains "workflow requires confirm_sha" "confirm_sha:" "$WF"
check_contains "workflow requires prev_backend" "prev_backend:" "$WF"
check_contains "workflow requires prev_frontend" "prev_frontend:" "$WF"
check_contains "workflow requires venv" "venv:" "$WF"

check_contains "workflow invokes deploy orchestrator" "deploy-approved.sh" "$WF"
check_contains "workflow reads version from package" "package.json" "$WF"
check_contains "workflow generates timestamp" "date -u +%Y%m%d-%H%M%S" "$WF"
check_contains "workflow packages with provenance" "dirty_files=0" "$WF"
check_contains "ssh terminates options before destination" '-- "$user@$host" "$cmd"' "$REL/deploy-approved.sh"
check_absent "ssh never passes -- after destination" '"$user@$host" --' "$REL/deploy-approved.sh"
check_contains "remote backup checks live systemd cwd" "live systemd WorkingDirectory" "$REL/deploy-remote.sh"
check_contains "remote backup checks live nginx root" "live nginx root" "$REL/deploy-remote.sh"
check_contains "remote backup verifies baseline stamp" "baseline_cwd=" "$REL/deploy-remote.sh"
check_contains "remote backup verifies active root stamp" "active_root=" "$REL/deploy-remote.sh"
check_contains "migration verifies stamped dump is non-empty" '[ -s "$state/$dump" ]' "$REL/deploy-remote.sh"
check_contains "migration requires safe dump filename" '^[A-Za-z0-9._-]+$' "$REL/deploy-remote.sh"
check_contains "workflow pins pnpm action" "pnpm/action-setup@v4" "$WF"
check_contains "workflow pins pnpm version" "version: 10.34.5" "$WF"
check_contains "workflow caches pnpm store" "cache: pnpm" "$WF"
check_contains "workflow cache uses pnpm lockfile" "cache-dependency-path: pnpm-lock.yaml" "$WF"
check_order "pnpm setup precedes node cache" "pnpm/action-setup@v4" "cache: pnpm" "$WF"
check_absent "workflow does not use corepack" "corepack enable" "$WF"

if awk 'BEGIN { jobs = 0; bad = 0 } /^jobs:/ { jobs = 1 } /secrets\./ && !jobs { bad = 1 } END { exit bad }' "$WF"; then
  pass "secrets appear only inside the jobs section"
else
  fail "secrets appear only inside the jobs section"
fi

for f in "$REL/deploy-approved.sh" "$REL/deploy-remote.sh" "$REL/tests/test-deploy-workflow.sh"; do
  if awk 'NR > 1 { if ($0 ~ /^[[:space:]]*#!/) next; if ($0 ~ /^[[:space:]]*#/) bad = 1 } END { exit bad }' "$f"; then
    pass "no comments in $(basename "$f")"
  else
    fail "no comments in $(basename "$f")"
  fi
done

if awk '/^[[:space:]]*#/ { bad = 1 } END { exit bad }' "$WF"; then
  pass "no comments in deploy.yml"
else
  fail "no comments in deploy.yml"
fi

GOOD_LOG="$WORK/good.log"
GOOD_OUT="$WORK/good.out"
if run_default "$GOOD_LOG" "$GOOD_OUT"; then pass "approved owner dispatch succeeds"; else fail "approved owner dispatch succeeds"; fi
check_contains "backend package uploaded" "scp" "$GOOD_LOG"
check_contains "remote verification runs on backend" "deploy-remote.sh verify-upload" "$GOOD_LOG"
check_contains "backend backup runs" "deploy-remote.sh backup-backend" "$GOOD_LOG"
check_contains "frontend backup runs" "deploy-remote.sh backup-frontend" "$GOOD_LOG"
check_contains "backend prepare runs" "deploy-remote.sh prepare-backend" "$GOOD_LOG"
check_contains "frontend prepare runs" "deploy-remote.sh prepare-frontend" "$GOOD_LOG"
check_contains "dependency audit runs" "deploy-remote.sh check-deps" "$GOOD_LOG"
check_contains "target head is resolved" "alembic-head" "$GOOD_LOG"
check_contains "migration step runs" "deploy-remote.sh migrate" "$GOOD_LOG"
check_contains "backend activation runs" "deploy-remote.sh activate-backend" "$GOOD_LOG"
check_contains "frontend activation runs" "deploy-remote.sh activate-frontend" "$GOOD_LOG"
check_contains "edge cache warm runs" "deploy-remote.sh warm-cache" "$GOOD_LOG"
check_contains "activation uses resolved head" "c9d1e5a7b3f2" "$GOOD_LOG"
check_absent "no pip install in remote commands" "pip install" "$GOOD_LOG"
check_absent "private key content is not logged" "test-backend-key-content" "$GOOD_LOG"
check_absent "frontend key content is not logged" "test-frontend-key-content" "$GOOD_LOG"
check_order "backup precedes prepare" "deploy-remote.sh backup-backend" "deploy-remote.sh prepare-backend" "$GOOD_LOG"
check_order "prepare precedes dependency audit" "deploy-remote.sh prepare-backend" "deploy-remote.sh check-deps" "$GOOD_LOG"
check_order "dependency audit precedes migration" "deploy-remote.sh check-deps" "deploy-remote.sh migrate" "$GOOD_LOG"
check_order "migration precedes backend activation" "deploy-remote.sh migrate" "deploy-remote.sh activate-backend" "$GOOD_LOG"
check_order "backend activation precedes frontend activation" "deploy-remote.sh activate-backend" "deploy-remote.sh activate-frontend" "$GOOD_LOG"
check_order "frontend activation precedes cache warm" "deploy-remote.sh activate-frontend" "deploy-remote.sh warm-cache" "$GOOD_LOG"

GATE_LOG="$WORK/gate.log"
GATE_OUT="$WORK/gate.out"
gate_case() {
  local desc="$1" event="$2" ref="$3" actor="$4" trig="$5" sha="$6"
  if run_case "$GATE_LOG" "$event" "$ref" "$actor" owner "$trig" "$sha" "$PKG" "$PREV_BACKEND" "$PREV_FRONTEND" "$VENV" > "$GATE_OUT" 2>&1; then
    fail "$desc"
  else
    pass "$desc"
  fi
  if [ -s "$GATE_LOG" ]; then fail "$desc leaves no SSH traffic"; else pass "$desc leaves no SSH traffic"; fi
}

gate_case "push event is refused" "push" refs/heads/main owner owner "$SHA"
gate_case "pull request event is refused" "pull_request" refs/heads/main owner owner "$SHA"
gate_case "non-main ref is refused" workflow_dispatch refs/heads/feature owner owner "$SHA"
gate_case "non-owner actor is refused" workflow_dispatch refs/heads/main visitor owner "$SHA"
gate_case "non-owner triggering actor is refused" workflow_dispatch refs/heads/main owner visitor "$SHA"
gate_case "mismatched SHA is refused" workflow_dispatch refs/heads/main owner owner "$BAD_SHA"

BAD_PATH="$WORK/badpath"
if run_case "$GATE_LOG" workflow_dispatch refs/heads/main owner owner owner "$SHA" "$PKG" "/opt/hs-study/releases/old;touch $BAD_PATH" "$PREV_FRONTEND" "$VENV" > "$GATE_OUT" 2>&1; then
  fail "shell metacharacter in prev_backend is refused"
else
  pass "shell metacharacter in prev_backend is refused"
fi
check "metacharacter path creates no file" test ! -e "$BAD_PATH"
check "gate rejection leaves no SSH traffic" test ! -s "$GATE_LOG"

if run_case "$GATE_LOG" workflow_dispatch refs/heads/main owner owner owner "$SHA" "$PKG" "$PREV_BACKEND/../old" "$PREV_FRONTEND" "$VENV" > "$GATE_OUT" 2>&1; then
  fail "parent traversal in prev_backend is refused"
else
  pass "parent traversal in prev_backend is refused"
fi
check "gate rejection leaves no SSH traffic" test ! -s "$GATE_LOG"

if run_case "$GATE_LOG" workflow_dispatch refs/heads/main owner owner owner "$SHA" "$PKG" "$PREV_BACKEND" "$PREV_FRONTEND" "relative/venv" > "$GATE_OUT" 2>&1; then
  fail "relative venv is refused"
else
  pass "relative venv is refused"
fi
check "gate rejection leaves no SSH traffic" test ! -s "$GATE_LOG"

if run_case "$GATE_LOG" workflow_dispatch refs/heads/main owner owner owner "$(printf 'A%.0s' {1..40})" "$PKG" "$PREV_BACKEND" "$PREV_FRONTEND" "$VENV" > "$GATE_OUT" 2>&1; then
  fail "uppercase SHA is refused"
else
  pass "uppercase SHA is refused"
fi
check "gate rejection leaves no SSH traffic" test ! -s "$GATE_LOG"

DIRTY_PKG="$WORK/dirty-pkg"
make_package "$DIRTY_PKG" "$SHA" 1 "$EMPTY_SHA256"
if run_case "$GATE_LOG" workflow_dispatch refs/heads/main owner owner owner "$SHA" "$DIRTY_PKG" "$PREV_BACKEND" "$PREV_FRONTEND" "$VENV" > "$GATE_OUT" 2>&1; then
  fail "dirty package provenance is refused"
else
  pass "dirty package provenance is refused"
fi
check "gate rejection leaves no SSH traffic" test ! -s "$GATE_LOG"

STATUS_PKG="$WORK/status-pkg"
make_package "$STATUS_PKG" "$SHA" 0 "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
if run_case "$GATE_LOG" workflow_dispatch refs/heads/main owner owner owner "$SHA" "$STATUS_PKG" "$PREV_BACKEND" "$PREV_FRONTEND" "$VENV" > "$GATE_OUT" 2>&1; then
  fail "non-clean status hash is refused"
else
  pass "non-clean status hash is refused"
fi
check "gate rejection leaves no SSH traffic" test ! -s "$GATE_LOG"

FAKE_FAIL_PREPARE=1
if run_default "$GATE_LOG" "$GATE_OUT"; then
  fail "preparation failure aborts deployment"
else
  pass "preparation failure aborts deployment"
fi
FAKE_FAIL_PREPARE=0
check_absent "preparation failure never activates backend" "deploy-remote.sh activate-backend" "$GATE_LOG"
check_absent "preparation failure never activates frontend" "deploy-remote.sh activate-frontend" "$GATE_LOG"

FAKE_FAIL_MIGRATE=1
if run_default "$GATE_LOG" "$GATE_OUT"; then
  fail "migration failure aborts deployment"
else
  pass "migration failure aborts deployment"
fi
FAKE_FAIL_MIGRATE=0
check_absent "migration failure never activates backend" "deploy-remote.sh activate-backend" "$GATE_LOG"

check "fake SSH never creates remote paths locally" test ! -e "$WORK/remote"

if bash "$REL/deploy-remote.sh" >/dev/null 2>&1; then fail "remote helper requires an action"; else pass "remote helper requires an action"; fi
if bash "$REL/deploy-remote.sh" verify-upload relative 0.2.0 20260101-000000 >/dev/null 2>&1; then fail "remote helper rejects relative paths"; else pass "remote helper rejects relative paths"; fi
if bash "$REL/deploy-remote.sh" activate-backend 0.2.0 20260101-000000 /opt/x /opt/y 'bad;head' >/dev/null 2>&1; then fail "remote helper rejects unsafe head"; else pass "remote helper rejects unsafe head"; fi
if bash "$REL/deploy-remote.sh" unknown-action >/dev/null 2>&1; then fail "remote helper rejects unknown action"; else pass "remote helper rejects unknown action"; fi

check_contains "same-version forwarding is explicit" "HS_ALLOW_SAME_VERSION=1" "$REL/deploy-remote.sh"

REMOTE_FX="$WORK/remote-fx"
mkdir -p "$REMOTE_FX/scripts" "$REMOTE_FX/bin" "$REMOTE_FX/prev/backend/app" "$REMOTE_FX/state" "$REMOTE_FX/prev-fe"
touch "$REMOTE_FX/prev/backend/app/main.py"
printf 'index\n' > "$REMOTE_FX/prev-fe/index.html"
cp "$REL/deploy-remote.sh" "$REMOTE_FX/scripts/"

cat > "$REMOTE_FX/scripts/backup-backend.sh" <<'FAKE'
#!/usr/bin/env bash
printf 'allow_same_version=%s\n' "${HS_ALLOW_SAME_VERSION:-unset}" >> "$FAKE_BACKUP_LOG"
printf 'args=%s\n' "$*" >> "$FAKE_BACKUP_LOG"
state="${HS_STATE_ROOT}/$1-$2"
mkdir -p "$state"
{
  printf 'state=verified\n'
  printf 'kind=backend\n'
  printf 'version=%s\n' "$1"
  printf 'ts=%s\n' "$2"
  printf 'baseline_cwd=%s/backend\n' "$3"
} > "$state/backup-verified.txt"
exit 0
FAKE
chmod +x "$REMOTE_FX/scripts/backup-backend.sh"

cat > "$REMOTE_FX/scripts/backup-frontend.sh" <<'FAKE'
#!/usr/bin/env bash
printf 'frontend_backup_called\n' >> "$FAKE_BACKUP_LOG"
exit 0
FAKE
chmod +x "$REMOTE_FX/scripts/backup-frontend.sh"

cat > "$REMOTE_FX/bin/id" <<'FAKE'
#!/usr/bin/env bash
printf '0\n'
FAKE
chmod +x "$REMOTE_FX/bin/id"

cat > "$REMOTE_FX/bin/systemctl" <<'FAKE'
#!/usr/bin/env bash
printf '%s\n' "${FAKE_LIVE_CWD}"
FAKE
chmod +x "$REMOTE_FX/bin/systemctl"

BACKUP_LOG="$REMOTE_FX/backup.log"
: > "$BACKUP_LOG"
if env PATH="$REMOTE_FX/bin:$PATH" HS_STATE_ROOT="$REMOTE_FX/state" FAKE_BACKUP_LOG="$BACKUP_LOG" FAKE_LIVE_CWD="$REMOTE_FX/prev/backend" \
  bash "$REMOTE_FX/scripts/deploy-remote.sh" backup-backend 0.2.0 "$TS" "$REMOTE_FX/prev" > "$REMOTE_FX/out.log" 2>&1; then
  pass "remote backup accepts matching live systemd cwd"
else
  fail "remote backup accepts matching live systemd cwd"
fi
check_contains "same-version env reaches backup script" "allow_same_version=1" "$BACKUP_LOG"
check_contains "backup script receives version timestamp and previous" "args=0.2.0 $TS $REMOTE_FX/prev" "$BACKUP_LOG"

: > "$BACKUP_LOG"
if env PATH="$REMOTE_FX/bin:$PATH" HS_STATE_ROOT="$REMOTE_FX/state" FAKE_BACKUP_LOG="$BACKUP_LOG" FAKE_LIVE_CWD="$REMOTE_FX/other" \
  bash "$REMOTE_FX/scripts/deploy-remote.sh" backup-backend 0.2.0 "$TS" "$REMOTE_FX/prev" > "$REMOTE_FX/out.log" 2>&1; then
  fail "systemd cwd mismatch prevents backup"
else
  pass "systemd cwd mismatch prevents backup"
fi
check "systemd cwd mismatch never calls backup" test ! -s "$BACKUP_LOG"

printf 'server {\n    root /wrong/dist;\n}\n' > "$REMOTE_FX/nginx.conf"
: > "$BACKUP_LOG"
if env PATH="$REMOTE_FX/bin:$PATH" HS_NGINX_CONF="$REMOTE_FX/nginx.conf" FAKE_BACKUP_LOG="$BACKUP_LOG" \
  bash "$REMOTE_FX/scripts/deploy-remote.sh" backup-frontend 0.2.0 "$TS" "$REMOTE_FX/prev-fe" > "$REMOTE_FX/out.log" 2>&1; then
  fail "nginx root mismatch prevents backup"
else
  pass "nginx root mismatch prevents backup"
fi
check "nginx root mismatch never calls backup" test ! -s "$BACKUP_LOG"

MISSING_STATE="$REMOTE_FX/state-missing/0.2.0-$TS"
mkdir -p "$MISSING_STATE"
printf 'dummy\n' > "$MISSING_STATE/dummy"
( cd "$MISSING_STATE" && sha256sum dummy > SHA256SUMS )
{
  printf 'state=verified\n'
  printf 'kind=backend\n'
  printf 'version=0.2.0\n'
  printf 'ts=%s\n' "$TS"
  printf 'dump=missing.dump\n'
} > "$MISSING_STATE/backup-verified.txt"

if env PATH="$REMOTE_FX/bin:$PATH" HS_STATE_ROOT="$REMOTE_FX/state-missing" \
  bash "$REMOTE_FX/scripts/deploy-remote.sh" migrate 0.2.0 "$TS" /opt/hs-study/releases/0.2.0-unused c9d1e5a7b3f2 \
  > "$REMOTE_FX/out.log" 2>&1; then
  fail "migration refuses a stamped dump that is absent"
else
  pass "migration refuses a stamped dump that is absent"
fi

check_absent "migration does not reference production env" "production.env" "$REL/deploy-remote.sh"
check_contains "migration uses offline SQL" "--sql" "$REL/deploy-remote.sh"
check_contains "migration applies with owner psql" "ON_ERROR_STOP=1" "$REL/deploy-remote.sh"
check_contains "owner psql disables .psqlrc" '"$psql" -X' "$REL/deploy-remote.sh"

MIG_FX="$WORK/migrate-fx"
MIG_STATE="$MIG_FX/state/0.2.0-$TS"
mkdir -p "$MIG_FX/scripts" "$MIG_FX/bin" "$MIG_FX/pgbin" "$MIG_FX/release/backend" "$MIG_FX/release/.venv/bin" "$MIG_STATE"
cp "$REL/deploy-remote.sh" "$MIG_FX/scripts/"
touch "$MIG_FX/release/backend/alembic.ini"
printf 'dump\n' > "$MIG_STATE/study.dump"
( cd "$MIG_STATE" && sha256sum study.dump > SHA256SUMS )
{
  printf 'state=verified\n'
  printf 'kind=backend\n'
  printf 'version=0.2.0\n'
  printf 'ts=%s\n' "$TS"
  printf 'dump=study.dump\n'
} > "$MIG_STATE/backup-verified.txt"
printf 'c9d1e5a7b3f2' > "$MIG_FX/head"
: > "$MIG_FX/alembic.log"
: > "$MIG_FX/psql.log"

cat > "$MIG_FX/release/.venv/bin/alembic" <<'FAKE'
#!/usr/bin/env bash
printf 'alembic_args=%s\n' "$*" >> "$FAKE_ALEMBIC_LOG"
printf 'database_url=%s\n' "${DATABASE_URL:-unset}" >> "$FAKE_ALEMBIC_LOG"
case "$*" in
  *heads*)
    printf 'a4d8e2c7f901 (head)\n'
    ;;
  *upgrade*--sql*)
    printf 'BEGIN;\n\n'
    printf 'ALTER TABLE ai_models ADD COLUMN logo_url TEXT;\n\n'
    printf "UPDATE alembic_version SET version_num='a4d8e2c7f901' WHERE alembic_version.version_num = 'c9d1e5a7b3f2';\n\n"
    printf 'COMMIT;\n'
    ;;
  *)
    exit 3
    ;;
esac
exit 0
FAKE
chmod +x "$MIG_FX/release/.venv/bin/alembic"

cat > "$MIG_FX/pgbin/psql" <<'FAKE'
#!/usr/bin/env bash
case " $* " in
  *" -X "*) printf 'xflag=1\n' >> "$FAKE_PSQL_LOG" ;;
esac
if printf '%s' "$*" | grep -Fq -- "-tAc"; then
  printf 'mode=current\n' >> "$FAKE_PSQL_LOG"
  cat "$FAKE_HEAD_FILE"
  exit 0
fi
printf 'mode=apply\n' >> "$FAKE_PSQL_LOG"
cat > "$FAKE_APPLY_SQL"
if [ "${FAKE_FAIL_APPLY:-0}" = 1 ]; then
  exit 1
fi
printf 'a4d8e2c7f901' > "$FAKE_HEAD_FILE"
exit 0
FAKE
chmod +x "$MIG_FX/pgbin/psql"

cat > "$MIG_FX/bin/id" <<'FAKE'
#!/usr/bin/env bash
printf '0\n'
FAKE
chmod +x "$MIG_FX/bin/id"

cat > "$MIG_FX/bin/sudo" <<'FAKE'
#!/usr/bin/env bash
if [ "${1:-}" = "-n" ] && [ "${2:-}" = "-u" ] && [ "${3:-}" = "postgres" ]; then
  shift 3
fi
exec "$@"
FAKE
chmod +x "$MIG_FX/bin/sudo"

if env PATH="$MIG_FX/bin:$PATH" HS_STATE_ROOT="$MIG_FX/state" HS_PGBIN="$MIG_FX/pgbin" HS_DB_NAME=study HS_PG_USER=postgres \
  FAKE_ALEMBIC_LOG="$MIG_FX/alembic.log" FAKE_PSQL_LOG="$MIG_FX/psql.log" \
  FAKE_HEAD_FILE="$MIG_FX/head" FAKE_APPLY_SQL="$MIG_FX/applied.sql" \
  bash "$MIG_FX/scripts/deploy-remote.sh" migrate 0.2.0 "$TS" "$MIG_FX/release" a4d8e2c7f901 \
  > "$MIG_FX/out.log" 2>&1; then
  pass "migration applies offline SQL through the owner"
else
  fail "migration applies offline SQL through the owner"
fi
check_contains "offline SQL uses dialect-only URL" "database_url=postgresql+asyncpg:///__offline__" "$MIG_FX/alembic.log"
check_contains "owner psql receives apply" "mode=apply" "$MIG_FX/psql.log"
check_contains "owner psql calls use -X" "xflag=1" "$MIG_FX/psql.log"
check_contains "applied SQL adds logo_url" "ALTER TABLE ai_models ADD COLUMN logo_url TEXT;" "$MIG_FX/applied.sql"
check_contains "applied SQL updates alembic_version" "version_num='a4d8e2c7f901'" "$MIG_FX/applied.sql"
check_absent "applied SQL strips outer BEGIN" "BEGIN;" "$MIG_FX/applied.sql"
check_absent "applied SQL strips outer COMMIT" "COMMIT;" "$MIG_FX/applied.sql"
check_contains "migration result records owner mode" "mode=alembic-offline-owner-psql" "$MIG_STATE/migration-result.txt"

rm -f "$MIG_STATE/migration-result.txt"
printf 'c9d1e5a7b3f2' > "$MIG_FX/head"
: > "$MIG_FX/psql.log"
if env PATH="$MIG_FX/bin:$PATH" HS_STATE_ROOT="$MIG_FX/state" HS_PGBIN="$MIG_FX/pgbin" HS_DB_NAME=study HS_PG_USER=postgres \
  FAKE_ALEMBIC_LOG="$MIG_FX/alembic.log" FAKE_PSQL_LOG="$MIG_FX/psql.log" \
  FAKE_HEAD_FILE="$MIG_FX/head" FAKE_APPLY_SQL="$MIG_FX/applied.sql" FAKE_FAIL_APPLY=1 \
  bash "$MIG_FX/scripts/deploy-remote.sh" migrate 0.2.0 "$TS" "$MIG_FX/release" a4d8e2c7f901 \
  > "$MIG_FX/out.log" 2>&1; then
  fail "owner apply failure aborts migration"
else
  pass "owner apply failure aborts migration"
fi
check "owner apply failure leaves head unchanged" test "$(cat "$MIG_FX/head")" = "c9d1e5a7b3f2"
check "owner apply failure writes no result" test ! -e "$MIG_STATE/migration-result.txt"

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
