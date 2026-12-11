#!/usr/bin/env bash
# Ephemeral GitHub runner; project and credentials are unique to this smoke test.
set -euo pipefail
shopt -s inherit_errexit
export COMPOSE_PROJECT_NAME="smoke-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
export PRIMARY_DOMAIN=localhost SERVER_NAME=localhost APP_ORIGIN=https://localhost
export CERT_DIR="$RUNNER_TEMP/cert" CERTBOT_WEBROOT="$RUNNER_TEMP/webroot"
export SSL_CERT_PATH=/etc/letsencrypt/cert.pem SSL_KEY_PATH=/etc/letsencrypt/key.pem
mkdir -p "$CERT_DIR" "$CERTBOT_WEBROOT"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -addext subjectAltName=DNS:localhost -keyout "$CERT_DIR/key.pem" -out "$CERT_DIR/cert.pem" 2>/dev/null
export POSTGRES_PASSWORD=$(openssl rand -hex 24)
app_password=$(openssl rand -hex 24)
migration_password=$(openssl rand -hex 24)
export MIGRATE_DATABASE_URL="postgresql+psycopg://jumoon_migrate:$migration_password@db/jumoon"
export DATABASE_URL="postgresql+psycopg://jumoon_app:$app_password@db/jumoon"
# .env.uat.example 自带 UAT 项目名、占位连接串、真实域名与证书路径，
# 作为 --env-file 传入会覆盖本脚本导出的隔离值，必须整体剔除后重新写入。
smoke_env="$RUNNER_TEMP/smoke.env"
grep -vE '^(COMPOSE_PROJECT_NAME|POSTGRES_PASSWORD|DATABASE_URL|MIGRATE_DATABASE_URL|PRIMARY_DOMAIN|SERVER_NAME|APP_ORIGIN|CERT_DIR|CERTBOT_WEBROOT|SSL_CERT_PATH|SSL_KEY_PATH)=' \
  .env.uat.example > "$smoke_env"
{
  printf 'COMPOSE_PROJECT_NAME=%s\n' "$COMPOSE_PROJECT_NAME"
  printf 'POSTGRES_PASSWORD=%s\n' "$POSTGRES_PASSWORD"
  printf 'DATABASE_URL=%s\n' "$DATABASE_URL"
  printf 'MIGRATE_DATABASE_URL=%s\n' "$MIGRATE_DATABASE_URL"
  printf 'PRIMARY_DOMAIN=%s\n' "$PRIMARY_DOMAIN"
  printf 'SERVER_NAME=%s\n' "$SERVER_NAME"
  printf 'APP_ORIGIN=%s\n' "$APP_ORIGIN"
  printf 'CERT_DIR=%s\n' "$CERT_DIR"
  printf 'CERTBOT_WEBROOT=%s\n' "$CERTBOT_WEBROOT"
  printf 'SSL_CERT_PATH=%s\n' "$SSL_CERT_PATH"
  printf 'SSL_KEY_PATH=%s\n' "$SSL_KEY_PATH"
} >> "$smoke_env"
dc() { docker compose --env-file "$smoke_env" "$@"; }
trap 'dc --profile migrate down -v' EXIT
dc up -d --wait db
dc exec -T db psql -U postgres -d jumoon -v ON_ERROR_STOP=1 -v pw="$app_password" -v migrate_pw="$migration_password" <<'SQL'
CREATE ROLE jumoon_app LOGIN PASSWORD :'pw';
CREATE ROLE jumoon_migrate LOGIN PASSWORD :'migrate_pw';
GRANT CREATE, USAGE ON SCHEMA public TO jumoon_migrate;
ALTER DEFAULT PRIVILEGES FOR ROLE jumoon_migrate GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO jumoon_app;
ALTER DEFAULT PRIVILEGES FOR ROLE jumoon_migrate GRANT USAGE, SELECT ON SEQUENCES TO jumoon_app;
SQL
export CURL_CA_BUNDLE="$CERT_DIR/cert.pem"
# Docker's data and volume mountpoints are root-only on hosted Ubuntu.
sudo -E env "DOCKER_CONFIG=${DOCKER_CONFIG:-$HOME/.docker}" bash deploy.sh \
  --sha "$GITHUB_SHA" --frontend-image "$FRONTEND_IMAGE" --backend-image "$BACKEND_IMAGE" \
  --alembic-revision "$ALEMBIC_REVISION" --env-file "$smoke_env" --state-dir "$RUNNER_TEMP/smoke-state"
dc exec -T frontend nginx -t
request() { curl -sS --cacert "$CERT_DIR/cert.pem" "$@"; }
request --retry 10 --retry-connrefused --retry-delay 1 -f https://localhost/admin-api/healthz | jq -e '.data.status=="ok"'
employee_password=$(openssl rand -hex 24)
printf '%s\n' "$employee_password" | dc exec -T backend python -m app.create_employee smoke@example.invalid Smoke --role bd
auth=https://localhost/admin-api/system/auth
headers=(-H 'Origin: https://localhost' -H 'X-Jumoon-CSRF: 1' -H 'Content-Type: application/json')
post() {
  local result="$RUNNER_TEMP/response.json"
  [[ $(request -w '%{http_code}' -o "$result" "${headers[@]}" "$@") == 200 ]]
  jq -er '.data.accessToken' "$result"
}
token=$(post -d "$(jq -nc --arg p "$employee_password" '{email:"smoke@example.invalid",password:$p}')" "$auth/login")
token=$(post -H "Authorization: Bearer $token" -d "$(jq -nc --arg p "$employee_password" \
  --arg n "$(openssl rand -hex 24)" '{oldPassword:$p,newPassword:$n}')" "$auth/change-password")
[[ $(request -o "$RUNNER_TEMP/permission.json" -w '%{http_code}' -H "Authorization: Bearer $token" "$auth/get-permission-info") == 200 ]]
jq -e '.data.user.email=="smoke@example.invalid"' "$RUNNER_TEMP/permission.json"
[[ $(request -o /dev/null -w '%{http_code}' https://localhost/umi.missing.js) == 404 ]]
