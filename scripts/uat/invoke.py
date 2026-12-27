"""Call exactly one preinstalled UAT command. No arbitrary remote command text."""
import errno
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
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
    with open(env["GITHUB_STEP_SUMMARY"], "a") as summary:
        print("Shanghai ECS accepted the release. See Public HTTPS for the external check.", file=summary)


def public_get(url):
    # Retry only a read-only connection failure. Never suppress TLS or HTTP errors.
    for attempt in range(2):
        try:
            with urllib.request.urlopen(url, timeout=15) as response:
                require(response.status == 200 and response.url == url, "unexpected HTTPS response")
                return response.read()
        except (urllib.error.HTTPError, ssl.SSLError):
            raise
        except OSError as exc:
            cause = exc.reason if isinstance(exc, urllib.error.URLError) else exc
            if isinstance(cause, ssl.SSLError) or not (
                isinstance(cause, (TimeoutError, ConnectionResetError, ConnectionRefusedError,
                                   ConnectionAbortedError, socket.gaierror))
                or getattr(cause, "errno", None) in (errno.ENETUNREACH, errno.EHOSTUNREACH)
            ):
                raise
            if attempt:
                print(f"::warning title=Public HTTPS unavailable::{url} ({type(cause).__name__}). "
                      "ECS accepted the release. Verify from another network.")
                return None
            time.sleep(2)


def verify_public(env):
    require(re.fullmatch("[0-9a-f]{40}", env["GITHUB_SHA"]), "invalid Git SHA")
    print(f"Public HTTPS client: Python {sys.version.split()[0]}, {ssl.OPENSSL_VERSION}", flush=True)
    expected = {"ready": True, "revision": "0021_import_creator_matches", "version": env["GITHUB_SHA"]}
    checks = (
        (f"https://{DOMAIN}/admin-api/healthz", lambda data: json.loads(data) == expected, "public UAT version mismatch"),
        (f"https://{DOMAIN}/login", lambda data: b"/umi.js" in data, "invalid public login page"),
        ("https://www.zimage.store/api/health/ready", lambda data: json.loads(data)["status"] == "ok", "ZImage not ready"),
    )
    with open(env["GITHUB_STEP_SUMMARY"], "a") as summary:
        for url, valid, message in checks:
            data = public_get(url)
            if data is None:
                print(f"- **Unverified** {url} — runner connection failed twice.", file=summary)
                continue
            require(valid(data), message)
            print(f"Verified {url}", flush=True)
            print(f"- Verified {url}", file=summary)


def main(args, env):
    if args == ["--public"]:
        return verify_public(env)
    require(args in (["--check"], ["--invoke"]), "expected --check, --invoke or --public")
    validate(env)
    if args == ["--invoke"]:
        publish(env)


if __name__ == "__main__":
    main(sys.argv[1:], os.environ)
