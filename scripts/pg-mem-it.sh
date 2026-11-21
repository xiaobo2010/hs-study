#!/usr/bin/env bash
# M5 专用：pgvector 下推检索集成测试（起独立容器，端口避开 pg-it.sh 的 55432）
set -euo pipefail

NAME="hs-pg-mem-it"
PORT="55433"
PGURL="postgresql+asyncpg://postgres:hsit@127.0.0.1:${PORT}/postgres"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

docker rm -f "$NAME" >/dev/null 2>&1 || true

docker run --rm -d --name "$NAME" \
  -e POSTGRES_PASSWORD=hsit \
  -p "127.0.0.1:${PORT}:5432" \
  pgvector/pgvector:pg17

cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT

ready=0
for _ in $(seq 1 30); do
  if docker exec "$NAME" pg_isready -U postgres >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done
if [ "$ready" -ne 1 ]; then
  echo "postgres 未就绪（等待 30s）" >&2
  exit 1
fi

cd "$SCRIPT_DIR/../backend"
SCHEMA_AUTO_CREATE=false PG_TEST_URL="$PGURL" .venv/bin/python -m pytest \
  tests/test_pg_memory_search.py tests/test_pg_integration.py -v
