#!/usr/bin/env bash
set -euo pipefail
# The preinstalled Cloud Assistant command has four named parameters.
parameters=$(jq -nc --arg sha "$GITHUB_SHA" --arg frontend_image "$FRONTEND_IMAGE" \
  --arg backend_image "$BACKEND_IMAGE" --arg alembic_revision "$ALEMBIC_REVISION" \
  '{$sha,$frontend_image,$backend_image,$alembic_revision}')
instances=$(jq -nc --arg instance "$INSTANCE_ID" '[$instance]')
tip=$(git ls-remote --exit-code origin "refs/heads/$GITHUB_REF_NAME" | cut -f1)
[[ $tip == "$GITHUB_SHA" ]] || { echo "Superseded by $tip; skipping host invocation"; exit 0; }
invoke=$(aliyun ecs InvokeCommand --region "$REGION" --CommandId "$COMMAND_ID" \
  --InstanceId "$instances" --Parameters "$parameters" | jq -er .InvokeId)
for ((attempt=0;attempt<180;attempt++)); do
  result=$(aliyun ecs DescribeInvocationResults --region "$REGION" --InvokeId "$invoke" --InstanceId "$INSTANCE_ID" \
    | jq -c '.Invocation.InvocationResults.InvocationResult[0] // {} | {status:.InvocationStatus,output:.Output,code:.ExitCode}')
  status=$(jq -r '.status // "Pending"' <<<"$result")
  case "$status" in
    Pending|Scheduled|Running|Stopping) sleep 10 ;;
    *)
      jq -r '.output // ""' <<<"$result" | base64 -d
      echo "Invocation $invoke: $status"
      [[ $status == Success && $(jq -r .code <<<"$result") == 0 ]]
      exit
      ;;
  esac
done
echo "Timed out waiting for $invoke" >&2
exit 1
