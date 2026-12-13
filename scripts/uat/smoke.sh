#!/usr/bin/env bash
# APP_IMAGE is the actual registry digest. Always create a throwaway stack.
set -euo pipefail
umask 077
: "${APP_IMAGE:?}" "${PG_IMAGE:?}" "${GITHUB_SHA:?}"
[[ $APP_IMAGE =~ @sha256:[a-f0-9]{64}$ && $GITHUB_SHA =~ ^[a-f0-9]{40}$ ]]
SMOKE_DIR=$(mktemp -d)
export SMOKE_DIR
stack="smoke-$(openssl rand -hex 8)"
POSTGRES_PASSWORD=$(openssl rand -hex 24)
export POSTGRES_DB=smoke POSTGRES_USER=postgres POSTGRES_PASSWORD
app_key=$(openssl rand -hex 24)
migration_key=$(openssl rand -hex 24)
export DATABASE_URL="postgresql+psycopg://jumoon_app:$app_key@db/smoke"
export MIGRATE_DATABASE_URL="postgresql+psycopg://jumoon_migrate:$migration_key@db/smoke"
compose() {
  docker compose --env-file /dev/null -p "$stack" -f ops/uat/compose.uat.yaml \
    -f scripts/uat/smoke.yaml "$@"
}
trap 'rm -rf "$SMOKE_DIR"' EXIT
mkdir "$SMOKE_DIR/certs"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=portal' \
  -addext 'subjectAltName=DNS:portal' -keyout "$SMOKE_DIR/certs/privkey.pem" \
  -out "$SMOKE_DIR/certs/fullchain.pem" 2>/dev/null
# The client runs as uid 10001. Only the ephemeral public certificate is mounted there.
chmod 0644 "$SMOKE_DIR/certs/fullchain.pem"
# All HTTP traffic remains on an internal Docker network.
sed 's|http://127.0.0.1:18443;|http://app:8000;|' ops/uat/uat.zimage.store.conf > "$SMOKE_DIR/site.conf"
compose --profile migration config --format json | jq -e --arg stack "$stack" '
  .name == $stack and .networks.default.internal and
  (.volumes.pgdata.external != true) and .volumes.pgdata.name == ($stack + "_pgdata") and
  ([.services[].ports[]?] | length == 0) and
  .services.app.image == .services.migrate.image and
  .services.app.environment.DATABASE_URL != .services.migrate.environment.DATABASE_URL
' >/dev/null
trap 'compose --profile migration down -v --remove-orphans; rm -rf "$SMOKE_DIR"' EXIT
compose up -d --wait --wait-timeout 100 db
compose exec -T db psql -X -v ON_ERROR_STOP=1 -U postgres smoke <<SQL
CREATE ROLE jumoon_app LOGIN PASSWORD '$app_key';
CREATE ROLE jumoon_migrate LOGIN PASSWORD '$migration_key';
GRANT USAGE ON SCHEMA public TO jumoon_app;
GRANT USAGE, CREATE ON SCHEMA public TO jumoon_migrate;
ALTER DEFAULT PRIVILEGES FOR ROLE jumoon_migrate GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO jumoon_app;
ALTER DEFAULT PRIVILEGES FOR ROLE jumoon_migrate GRANT USAGE, SELECT ON SEQUENCES TO jumoon_app;
SQL
compose --profile migration run --rm --no-deps -T migrate
compose run --rm --no-deps -T -e TARGET_REV=wrong app python -c \
  'import site_entry; assert site_entry.readiness().status_code == 503; print("wrong revision: 503")'
password=$(openssl rand -hex 24)
printf '%s\n' "$password" | compose run --rm -T --no-deps app \
  python -m app.create_employee admin@example.invalid Admin --admin
compose up -d --no-deps --wait --wait-timeout 120 app
compose up -d --no-deps --wait --wait-timeout 90 portal
smoke_result=0
compose run --rm --no-deps -T -v "$SMOKE_DIR/certs/fullchain.pem:/tmp/ca.pem:ro" \
  -e "TEST_PASSWORD=$password" -e "EXPECTED_SHA=$GITHUB_SHA" app python - < scripts/uat/smoke.py || smoke_result=$?
for service in app db; do
  state=$(docker inspect --format '{{.State.Health.Status}} {{.RestartCount}} {{.State.OOMKilled}}' \
    "$(compose ps -a -q "$service")")
  echo "$service health, restarts, OOM: $state"
  test "$state" = 'healthy 0 false'
  compose exec -T "$service" sh -c 'cat /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory.events || true'
done
exit "$smoke_result"
