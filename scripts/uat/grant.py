"""Mint one repository-scoped Docker pull grant after the image has passed the checks."""
import base64
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from invoke import require, validate_release

# Never forward the registry credentials to an arbitrary challenge or a redirect.
REALM = "https://dockerauth.cn-hangzhou.aliyuncs.com/auth"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def pull_token(repo, digest, username, password):
    host, path = repo.split("/", 1)
    url = f"https://{host}/v2/{path}/manifests/{digest}"
    scope = f"repository:{path}:pull"
    client = build_opener(NoRedirect())
    try:
        with client.open(Request(url, method="HEAD"), timeout=20):
            raise RuntimeError("registry must require authentication")
    except HTTPError as exc:
        with exc:
            require(exc.code == 401, "registry challenge failed")
            challenge = exc.headers.get("WWW-Authenticate", "")
    require(challenge.lower().startswith("bearer "), "expected a Docker bearer challenge")
    params = dict(re.findall(r'(\w+)="([^"]+)"', challenge))
    service = params.get("service", "")
    require(params.get("realm") == REALM and params.get("scope") == scope
            and re.fullmatch(r"registry\.aliyuncs\.com:cn-shanghai:\d+", service), "unexpected ACR challenge")
    auth = base64.b64encode(f"{username}:{password}".encode()).decode()
    req = Request(REALM + "?" + urlencode(dict(service=service, scope=scope, account=username)),
                  headers={"Authorization": "Basic " + auth})
    with client.open(req, timeout=20) as response:
        data = json.load(response)
    token = data.get("token") or data.get("access_token")
    require(isinstance(token, str) and 30 <= len(token) <= 4096, "no ACR pull grant")
    if token.count(".") == 2:
        # Check narrowing and expiry. The registry checks the signature in the HEAD below.
        claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "==="))
        access = claims.get("access", [])
        require(len(access) == 1 and access[0]["type"] == "repository" and access[0]["name"] == path
                and access[0]["actions"] == ["pull"], "expected pull access to just one repository")
        require(time.time() < claims["exp"] <= time.time() + 86400, "unexpected grant expiry")
    req = Request(url, method="HEAD", headers={"Authorization": "Bearer " + token,
                  "Accept": "application/vnd.docker.distribution.manifest.v2+json, application/vnd.oci.image.manifest.v1+json"})
    with client.open(req, timeout=20) as response:
        require(response.headers.get("Docker-Content-Digest") == digest, "registry digest mismatch")
    return token


def seal(cert_der, sha, ref, token):
    data = json.dumps([sha, ref, int(time.time()), token], separators=(",", ":")).encode()
    with tempfile.TemporaryDirectory() as folder:
        cert = Path(folder) / "recipient.pem"
        cert.write_text(ssl.DER_cert_to_PEM_cert(cert_der))
        encrypted = subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-aes-256-gcm",
                                    "-outform", "DER", str(cert)], input=data, capture_output=True, check=True)
    return base64.urlsafe_b64encode(encrypted.stdout).decode().rstrip("=")


def main():
    env = os.environ
    validate_release(env)
    repo, digest = env["UAT_BACKEND_REPO"], env["APP_DIGEST"]
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", digest), "bad digest")
    token = pull_token(repo, digest, env["ACR_USER"], env["ACR_PASSWORD"])
    grant = seal(base64.b64decode(env["UAT_PULL_CERT"], validate=True), env["GITHUB_SHA"], repo + "@" + digest, token)
    require(len(grant) <= 7000, "oversized pull grant")
    with open(env["GITHUB_OUTPUT"], "a") as out:
        print("grant=" + grant, file=out)
    print("ACR pull for verified digest authorized. Grant sealed for UAT.")


if __name__ == "__main__":
    main()
