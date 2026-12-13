#!/usr/bin/env bash
# Run on an isolated Linux runner. Neither a developer database nor an ECS volume is used.
set -euo pipefail
export npm_config_registry=https://registry.npmjs.org
pnpm install --frozen-lockfile --ignore-scripts
pnpm run setup
pnpm test
pnpm exec tsc --noEmit
pnpm build
node scripts/check-bundle.mjs

db=$(docker run --rm -d -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=empty_test \
  -p 127.0.0.1::5432 "$PG_IMAGE")
trap 'docker rm -f "$db" >/dev/null' EXIT
port=$(docker port "$db" 5432/tcp | cut -d: -f2)
deadline=$((SECONDS + 90))
until docker exec "$db" pg_isready -h 127.0.0.1 -U postgres -d empty_test >/dev/null; do
  if (( SECONDS > deadline )); then echo "PostgreSQL did not start"; exit 1; fi
  sleep 1
done
export DATABASE_URL="postgresql+psycopg://postgres@127.0.0.1:$port/empty_test"
(
  cd backend
  uv sync --locked
  source .venv/bin/activate
  test "$(alembic heads)" = "0018_business_deletion (head)"
  alembic upgrade head
  pytest -q
  docker exec "$db" createdb -U postgres upgrade_test
  export DATABASE_URL="postgresql+psycopg://postgres@127.0.0.1:$port/upgrade_test"
  alembic upgrade 0017_employee_deletion
  docker exec "$db" psql -X -U postgres -v ON_ERROR_STOP=1 upgrade_test \
    -c "INSERT INTO iam_role(code) VALUES ('upgrade_fixture')"
  alembic upgrade head
  rows=$(docker exec "$db" psql -XAt -U postgres upgrade_test \
    -c "SELECT count(*) FROM iam_role WHERE code='upgrade_fixture'")
  test "$rows" = 1
  echo "PostgreSQL 18: empty DB and 0017 -> 0018 OK"
)
python3 scripts/uat/check_dev.py
