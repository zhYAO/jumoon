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
  docker exec -i "$db" psql -X -U postgres -v ON_ERROR_STOP=1 upgrade_test < ../scripts/uat/upgrade-fixture.sql
  alembic upgrade head
  rows=$(docker exec -i "$db" psql -XAt -U postgres -v ON_ERROR_STOP=1 upgrade_test <<'SQL'
SELECT count(*) FROM finance_request r
JOIN finance_paid_payment p USING (application_no, project_id, applicant_id, currency, amount)
JOIN finance_project f ON f.id = r.project_id
JOIN iam_user u ON u.id = r.applicant_id
JOIN iam_user_role ur ON ur.user_id = u.id
JOIN iam_role role ON role.id = ur.role_id
WHERE r.application_no = 'upgrade-1' AND r.state = 'paid' AND r.amount = 12.34 AND r.currency = 'USD'
  AND f.owner_id = u.id AND u.email = 'upgrade@example.test' AND role.code IN ('bd', 'finance')
  AND f.deleted_at IS NULL AND r.deleted_at IS NULL;
SQL
  )
  test "$rows" = 2
  echo "PostgreSQL 18: empty DB and 0017 -> 0018 OK"
)
python3 scripts/uat/check_dev.py
