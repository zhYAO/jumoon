#!/usr/bin/env bash
# With no UAT destination, exercise registry round-trip on loopback only.
set -euo pipefail
: "${GITHUB_SHA:?}"
[[ $GITHUB_SHA =~ ^[a-f0-9]{40}$ ]]
tmp=$(mktemp -d)
registry_id=
cleanup() {
  if [[ -n $registry_id ]]; then docker rm -fv "$registry_id" >/dev/null; fi
  rm -rf "$tmp"
}
trap cleanup EXIT
if [[ -n ${PUBLISH_TO:-} ]]; then
  [[ $GITHUB_EVENT_NAME == push && $GITHUB_REF == refs/heads/uat && $RELEASE_ENABLED == true ]]
  repo=$PUBLISH_TO
else
  registry_id=$(docker run -d --rm -p 127.0.0.1::5000 \
    registry:3@sha256:66d78699d82f4e3d727920a71d4eea2fca96629a9179a92e3e5374c93283fdf5)
  repo="$(docker port "$registry_id" 5000/tcp)/jumoon/app"
fi
host_sha=$(cat ops/uat/{release.py,compose.uat.yaml,uat.zimage.store.conf} | sha256sum | cut -d' ' -f1)
docker buildx build --platform linux/amd64 -f Dockerfile.uat --build-arg "GIT_SHA=$GITHUB_SHA" \
  --build-arg "HOST_CONFIG_SHA=$host_sha" \
  --tag "$repo:$GITHUB_SHA" --push --provenance=false --metadata-file "$tmp/image.json" .
digest=$(jq -er '."containerimage.digest"' "$tmp/image.json")
[[ $digest =~ ^sha256:[a-f0-9]{64}$ ]]
export APP_IMAGE="$repo@$digest"
docker pull "$APP_IMAGE"
test "$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$APP_IMAGE")" = linux/amd64
if [[ $GITHUB_REF == refs/heads/release/setup-uat && -z ${PUBLISH_TO:-} ]]; then
  # Temporary allocation comparison on the private CI stack only.
  original=0
  bash scripts/uat/smoke.sh || original=$?
  echo "original result $original"
  sed -i '/^  app:$/a\    environment:\n      MALLOC_MMAP_THRESHOLD_: "131072"' scripts/uat/smoke.yaml
  echo 'mmap comparison start'
  bash scripts/uat/smoke.sh
  exit "$original"
fi
bash scripts/uat/smoke.sh
echo "Verified image: $digest"
if [[ -n ${GITHUB_OUTPUT:-} ]]; then echo "digest=$digest" >> "$GITHUB_OUTPUT"; fi
