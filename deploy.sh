#!/usr/bin/env bash
# Linux ECS, local Docker daemon, Compose v2, jq, curl and GNU coreutils.
set -Eeuo pipefail
umask 077
die() { echo "deploy: $*" >&2; exit 1; }

ENV_FILE=.env
COMPOSE_FILE=compose.yaml
STATE_DIR=/var/lib/jumoon/deploy
sha= revision= FRONTEND_IMAGE= BACKEND_IMAGE=
while (($#)); do
  [[ $# -ge 2 && -n $2 && $2 != --* ]] || die "missing value for $1"
  case "$1" in
    --sha) sha=$2 ;;
    --frontend-image) FRONTEND_IMAGE=$2 ;;
    --backend-image) BACKEND_IMAGE=$2 ;;
    --alembic-revision) revision=$2 ;;
    --env-file) ENV_FILE=$2 ;;
    --compose-file) COMPOSE_FILE=$2 ;;
    --state-dir) STATE_DIR=$2 ;;
    *) die "unknown option: $1" ;;
  esac
  shift 2
done
digest_re='^[a-z0-9][a-z0-9./:_-]*@sha256:[0-9a-f]{64}$'
[[ $sha =~ ^[0-9a-f]{40}$ && $revision =~ ^[a-zA-Z0-9_]{1,32}$ ]] || die "invalid SHA or revision"
[[ $FRONTEND_IMAGE =~ $digest_re && $BACKEND_IMAGE =~ $digest_re ]] || die "two registry digests required"
export FRONTEND_IMAGE BACKEND_IMAGE
dc() { docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"; }
mkdir -p "$STATE_DIR/manifests"
exec 9>"$STATE_DIR/deploy.lock"
flock -x 9
work=$(mktemp -d "$STATE_DIR/.release.XXXXXXXX")
manifests="$STATE_DIR/manifests"
current="$STATE_DIR/current.env"
previous="$STATE_DIR/previous.env"
revert=0
# current is the last accepted pair until the atomic commit, including on release two.
baseline=$current
[[ -f $baseline ]] || baseline=$previous
field() { sed -n "s/^$2=//p" "$1"; }
keep_tag() { printf '%s-release:%s-%s\n' "$project" "$1" "${2##*:}"; }

sync_assets() {
  local image=$1 record=$2
  # Mount the volume read-write only for this one-shot copier. All copies are
  # verified in the destination directory before rename, index is published last.
  docker run --cidfile "$work/copier.id" --rm -i --network none -v "$volume:/target" --entrypoint sh "$image" -es <<'COPY' >"$work/assets"
cd /opt/jumoon-dist
test -s index.html
find . -type f > /tmp/unsorted
sort /tmp/unsorted > /tmp/files
# Send the complete manifest before the first write, including on interruption.
cat /tmp/files
copy_one() {
  src=$1
  dst="/target/$src"
  mkdir -p "$(dirname "$dst")"
  cmp -s "$src" "$dst" && return 0
  tmp="$dst.tmp.$$"
  cp "$src" "$tmp"
  cmp "$src" "$tmp"
  chmod 644 "$tmp"
  mv -f "$tmp" "$dst"
}
while IFS= read -r f; do
  [ "$f" = ./index.html ] || copy_one "$f"
done < /tmp/files
copy_one ./index.html
COPY
  rm -f "$work/copier.id"
  if [[ -n $record ]]; then mv "$work/assets" "$record"; fi
}

fetch() {
  local proto=$1 port=$2 path=$3 wanted=$4
  shift 4
  local status
  status=$(curl --silent --show-error --max-time 10 --noproxy '*' \
    --resolve "$domain:$port:127.0.0.1" -D "$work/headers" -o "$work/body" \
    -w '%{http_code}' "$@" "$proto://$domain$path") || return 1
  [[ $status == "$wanted" ]] || { echo "$path returned $status, expected $wanted" >&2; return 1; }
}

basic() {
  # Nginx has no container health check; wait for its TLS listener on recreation.
  local ready=0
  for ((i=0;i<15;i++)); do
    if fetch https 443 /login 200; then ready=1; break; fi
    sleep 1
  done
  [[ $ready == 1 ]] || return 1
  grep -Eiq '^cache-control:.*no-cache' "$work/headers" || return 1
  fetch https 443 /admin-api/healthz 200 || return 1
  fetch https 443 /admin-api/system/auth/get-permission-info 401 || return 1
  grep -Eiq '^content-type: *application/json' "$work/headers" && jq -e 'type=="object"' "$work/body" >/dev/null
}

rollback() {
  if [[ ! -f $baseline ]]; then
    dc stop frontend backend
    return
  fi
  FRONTEND_IMAGE=$(field "$baseline" FRONTEND_IMAGE)
  BACKEND_IMAGE=$(field "$baseline" BACKEND_IMAGE)
  [[ $FRONTEND_IMAGE =~ $digest_re && $BACKEND_IMAGE =~ $digest_re ]] || return 1
  sync_assets "$FRONTEND_IMAGE" ""
  dc up -d --force-recreate --wait --wait-timeout 120 --no-deps backend
  dc up -d --force-recreate --no-deps frontend
  basic
}
finish() {
  local rc=$?
  trap - EXIT INT TERM HUP
  if ((revert)); then
    echo "Deployment interrupted before acceptance; restoring baseline" >&2
    set +e
    if [[ -s $work/copier.id ]]; then
      docker rm -f "$(cat "$work/copier.id")" >/dev/null 2>&1
      rm -f "$work/copier.id"
    fi
    if [[ -n ${manifest:-} && -s $work/assets && ! -f $manifest ]]; then
      mv "$work/assets" "$manifest"
    fi
    (set -e; rollback)
    local recovery=$?
    ((recovery == 0)) || echo "ROLLBACK FAILED ($recovery)" >&2
    rc=1
  fi
  rm -rf -- "$work"
  exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

dc --profile migrate config --format json >"$work/config"
project=$(jq -er .name "$work/config")
volume=$(jq -er .volumes.static.name "$work/config")
domain=$(jq -er .services.frontend.environment.PRIMARY_DOMAIN "$work/config")
docker_root=$(docker info -f '{{.DockerRootDir}}')
enough_disk() {
  local path available
  for path in "$docker_root" "$STATE_DIR" "$@"; do
    available=$(df -Pk -- "$path" | awk 'END {print $4}') || return 1
    ((available >= 3 * 1024 * 1024)) || return 1
  done
}
data_paths=()
for v in "$volume" "$(jq -er .volumes.pgdata.name "$work/config")"; do
  if mount=$(docker volume inspect -f '{{.Mountpoint}}' "$v" 2>/dev/null); then data_paths+=("$mount"); fi
done
if ! enough_disk "${data_paths[@]}"; then
  # A digest-only previous image can be dangling. Tag accepted images before pruning.
  for state in "$current" "$previous"; do
    [[ -f $state ]] || continue
    for key in FRONTEND_IMAGE BACKEND_IMAGE; do
      ref=$(field "$state" "$key")
      docker tag "$ref" "$(keep_tag "$key" "$ref")"
    done
  done
  docker image prune -f
  enough_disk "${data_paths[@]}" || die "less than 3 GiB available"
fi
docker pull "$FRONTEND_IMAGE"
docker tag "$FRONTEND_IMAGE" "$(keep_tag FRONTEND_IMAGE "$FRONTEND_IMAGE")"
docker pull "$BACKEND_IMAGE"
docker tag "$BACKEND_IMAGE" "$(keep_tag BACKEND_IMAGE "$BACKEND_IMAGE")"
dc up -d --wait db
migrate() { dc --profile migrate run --rm -T migrate alembic "$@"; }
db_revision() { migrate current | awk 'NF {print $1}'; }
running_backend=$(dc ps -q backend)
if [[ -n $running_backend ]]; then
  before=$(db_revision)
  if [[ $before =~ ^00(0[1-9]|1[0-8])_ ]]; then
    die "0019 drops legacy attachment columns; existing service requires a separate compatible migration"
  fi
fi
migrate upgrade head
[[ $(db_revision) == "$revision" ]] || die "unexpected migrated revision"

docker volume create --label "com.docker.compose.project=$project" --label com.docker.compose.volume=static "$volume" >/dev/null
revert=1
dc up -d --wait --wait-timeout 120 backend
manifest="$manifests/$(date -u +%Y%m%dT%H%M%S%N)-$sha.txt"
sync_assets "$FRONTEND_IMAGE" "$manifest"
dc up -d --force-recreate frontend
for service in frontend backend; do
  key=${service^^}_IMAGE
  id=$(docker inspect -f '{{if .State.Running}}{{.Image}}{{end}}' "$(dc ps -q "$service")")
  docker image inspect -f '{{json .RepoDigests}}' "$id" | jq -e --arg ref "${!key}" 'index($ref) != null' >/dev/null
done
[[ $(db_revision) == "$revision" ]] || die "revision changed"
dc exec -T backend python - <<'PY'
from urllib.request import urlopen
from sqlalchemy import text
from app.db import engine
assert urlopen("http://127.0.0.1:8000/admin-api/healthz", timeout=3).status == 200
with engine.connect() as conn:
    for table in ("finance_file", "finance_file_chunk", "finance_request_file"):
        conn.execute(text(f"SELECT * FROM {table} LIMIT 0"))
        for permission in ("INSERT", "UPDATE", "DELETE"):
            assert conn.scalar(text("SELECT has_table_privilege(:t, :p)"),
                               {"t": table, "p": permission}), (table, permission)
    assert conn.scalar(text("SELECT has_sequence_privilege(pg_get_serial_sequence('finance_file','id'),'USAGE')"))
PY
basic
fetch https 443 /login 200
asset=$(grep -Eo 'src="/[^"]*\.[0-9a-fA-F]{8,}\.js"' "$work/body" | sed -n '1{s/^src="//;s/"$//;p;}')
[[ -n $asset ]]
fetch https 443 "$asset" 200 -H 'Accept-Encoding: gzip'
grep -Eiq '^content-encoding: *gzip' "$work/headers"
grep -Eiq '^cache-control:.*immutable' "$work/headers"
fetch https 443 /umi.missing.js 404
fetch http 80 /admin-api/ 403
if [[ -f $current ]]; then cp "$current" "$work/previous"; mv "$work/previous" "$previous"; fi
cat >"$work/current" <<STATE
GIT_SHA=$sha
FRONTEND_IMAGE=$FRONTEND_IMAGE
BACKEND_IMAGE=$BACKEND_IMAGE
ALEMBIC_REVISION=$revision
COMPOSE_SHA256=$(sha256sum "$COMPOSE_FILE" | cut -d' ' -f1)
DEPLOY_SH_SHA256=$(sha256sum "$0" | cut -d' ' -f1)
DEPLOYED_AT=$(date -u +%FT%TZ)
STATE
mv "$work/current" "$current"
revert=0

# Only garbage-collect hashed assets, and only after a successful switch.
mapfile -t history < <(find "$manifests" -maxdepth 1 -name '*.txt' -type f | sort -r)
cat "${history[@]:0:5}" | sort -u >"$work/keep"
docker run --rm -i --network none -v "$volume:/target" --entrypoint sh "$FRONTEND_IMAGE" -ec '
  cat >/tmp/keep
  cd /target
  find . -type f > /tmp/files
  while IFS= read -r f; do
    if echo "$f" | grep -Eq "\.[[:xdigit:]]{8,}\.([[:alnum:]]+\.)*[[:alnum:]]+$" && ! grep -Fxq "$f" /tmp/keep; then
      rm -- "$f"
    fi
  done < /tmp/files
' <"$work/keep"
for old in "${history[@]:5}"; do rm -- "$old"; done
# Release-owned tags also cover images left by an interrupted migration or switch.
for state in "$current" "$previous"; do
  [[ -f $state ]] || continue
  for key in FRONTEND_IMAGE BACKEND_IMAGE; do
    keep_tag "$key" "$(field "$state" "$key")"
  done
done >"$work/keep-images"
docker image ls "$project-release" --format '{{.Repository}}:{{.Tag}}' >"$work/local-images"
while IFS= read -r tag; do
  if ! grep -Fxq "$tag" "$work/keep-images"; then docker image rm "$tag"; fi
done <"$work/local-images"
