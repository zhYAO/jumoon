"""Call exactly one preinstalled UAT command. No arbitrary remote command text."""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from uuid import uuid4

REGION = "cn-shanghai"
DOMAIN = "uat.zimage.store"


def require(value, message):
    if not value:
        raise RuntimeError(message)


def validate_release(env):
    require(env["GITHUB_REPOSITORY"] == "zhYAO/jumoon" and env["GITHUB_EVENT_NAME"] == "push"
            and env["GITHUB_REF"] == "refs/heads/uat" and env["RELEASE_ENABLED"] == "true", "not a release")
    require(env.get("GITHUB_REF_PROTECTED") == "true", "protect uat before enabling releases")
    require(re.fullmatch("[0-9a-f]{40}", env["GITHUB_SHA"]), "invalid Git SHA")
    require(re.fullmatch(r"[a-z0-9-]+\.cn-shanghai\.personal\.cr\.aliyuncs\.com/[a-z0-9_-]+/jumoon-backend",
                         env["UAT_BACKEND_REPO"]), "wrong registry")


def validate(env):
    validate_release(env)
    require(env["UAT_REGION"] == REGION and env["UAT_PLATFORM"] == "linux/amd64"
            and env["UAT_DOMAIN"] == DOMAIN, "wrong UAT target")
    account = re.fullmatch(r"acs:ram::(\d+):role/jumoon-uat-deploy", env["UAT_ROLE_ARN"])
    require(account and env["UAT_OIDC_PROVIDER_ARN"] ==
            f"acs:ram::{account[1]}:oidc-provider/github-actions-jumoon", "wrong OIDC role or provider")
    require(re.fullmatch("i-[a-z0-9]+", env["UAT_INSTANCE_ID"]), "missing UAT instance")
    require(re.fullmatch("c-[a-z0-9]+", env.get("UAT_APP_COMMAND_ID", "")),
            "configure UAT_APP_COMMAND_ID for the two-parameter command")
    tip = subprocess.check_output(["git", "ls-remote", "--exit-code", "origin", "refs/heads/uat"],
                                  text=True, timeout=30).split()[0]
    require(tip == env["GITHUB_SHA"], "superseded by a newer uat commit, not deployed")


def invocation(env):
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", env["APP_DIGEST"]), "bad image digest")
    grant = env.get("PULL_GRANT", "")
    require(re.fullmatch(r"[A-Za-z0-9_-]{100,7000}", grant), "missing or invalid sealed grant")
    parameters = json.dumps({"sha": env["GITHUB_SHA"], "app_digest": env["APP_DIGEST"] + "." + grant})
    return ["InvokeCommand", "--CommandId", env["UAT_APP_COMMAND_ID"],
            "--InstanceId.1", env["UAT_INSTANCE_ID"], "--ClientToken", str(uuid4()), "--Parameters", parameters]


def query(env, invoke_id):
    return ["DescribeInvocationResults", "--InvokeId", invoke_id, "--InstanceId", env["UAT_INSTANCE_ID"]]


def cli(args):
    return ["aliyun", "ecs", args[0], "--region", REGION, "--RegionId", REGION, *args[1:]]


def call(args):
    result = subprocess.run(cli(args), text=True, capture_output=True, timeout=45)
    if result.returncode:
        match = re.search(r"ErrorCode:\s*([A-Za-z0-9_.-]{1,90})", result.stderr)
        reason = match[1] if match else "CLI or transport error"
        raise RuntimeError(f"{args[0]} failed ({reason}). Check Cloud Assistant before retrying.")
    return json.loads(result.stdout)


def completed(response, env, invoke_id):
    rows = response["Invocation"]["InvocationResults"]["InvocationResult"]
    if not rows:
        return False
    require(len(rows) == 1, "ambiguous invocation results")
    item = rows[0]
    require(item["InstanceId"] == env["UAT_INSTANCE_ID"] and item["InvokeId"] == invoke_id
            and item["CommandId"] == env["UAT_APP_COMMAND_ID"], "unexpected command result")
    status = item["InvocationStatus"]
    if status in ("Pending", "Scheduled", "Running", "Stopping"):
        return False
    require(status == "Success" and item.get("ExitCode") == 0, f"Cloud Assistant: {status}, check ECS state")
    return True


def publish(env):
    # No automatic second invocation after a timeout or a lost response.
    result = call(invocation(env))
    invoke_id = result["InvokeId"]
    require(re.fullmatch(r"t-[a-zA-Z0-9-]+", invoke_id), "unrecognized InvokeId, reconcile before retrying")
    print(f"Cloud Assistant InvokeId={invoke_id}", flush=True)
    with open(env["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(f"Cloud Assistant `{invoke_id}` · `{env['GITHUB_SHA']}` · `{env['APP_DIGEST']}`", file=summary)
    deadline = time.monotonic() + 1200
    while time.monotonic() < deadline:
        if completed(call(query(env, invoke_id)), env, invoke_id):
            break
        time.sleep(10)
    else:
        raise RuntimeError("unknown final state, check InvokeId before retrying")

    def public(url):
        with urllib.request.urlopen(url, timeout=15) as response:
            require(response.status == 200 and response.url == url, "unexpected HTTPS response")
            return response.read()

    require(json.loads(public(f"https://{DOMAIN}/admin-api/healthz")) == {
        "ready": True, "revision": "0017_employee_deletion", "version": env["GITHUB_SHA"]
    }, "public UAT version mismatch")
    require(b"/umi.js" in public(f"https://{DOMAIN}/login"), "invalid public login page")
    require(json.loads(public("https://www.zimage.store/api/health/ready"))["status"] == "ok",
            "ZImage not ready")
    with open(env["GITHUB_STEP_SUMMARY"], "a") as summary:
        print("Deployment verified over HTTPS. ZImage healthy.", file=summary)


if __name__ == "__main__":
    validate(os.environ)
    if sys.argv[1:] == ["--invoke"]:
        publish(os.environ)
    else:
        require(sys.argv[1:] == ["--check"], "expected --check or --invoke")
