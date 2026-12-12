"""Single-host UAT only. Preinstalled by the administrator, never fetched at runtime."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.parse import urlsplit


ROOT = Path("/opt/jumoon/uat")
ENV = ROOT.parent / ".env.uat"
COMPOSE = ROOT / "compose.uat.yaml"
SITE = Path("/etc/nginx/conf.d/uat.zimage.store.conf")
STATE = ROOT / "versions.json"
REVISION = "0017_employee_deletion"
DOMAIN = "uat.zimage.store"
PROJECT = "jumoon-uat"
VOLUME = "jumoon-uat_pgdata"
SHA = r"[0-9a-f]{40}"
DIGEST = r"sha256:[0-9a-f]{64}"
REPO = r"[a-z0-9-]+\.cn-shanghai\.personal\.cr\.aliyuncs\.com/[a-z0-9_-]+/jumoon-backend"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*args, stdin=None, timeout=40):
    # Never echo Compose config, database URIs, or raw docker inspect output.
    result = subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=timeout)
    require(result.returncode == 0, f"{args[0]} {args[1]} failed ({result.returncode})")
    return result.stdout.strip()


def dc(*args, **kwargs):
    return command("docker", "compose", "-p", PROJECT, "--env-file", str(ENV), "-f", str(COMPOSE),
                   *args, **kwargs)


def request(raw):
    match = re.fullmatch(f"({SHA})\\n({DIGEST})\\n?", raw)
    require(match, "invalid release input")
    return {"sha": match[1], "digest": match[2]}


def fetch(path, expected=200, domain=DOMAIN, headers=False):
    args = ["curl", "--silent", "--show-error", "--noproxy", "*", "--max-time", "8",
            "--resolve", f"{domain}:443:127.0.0.1", "--resolve", f"{domain}:80:127.0.0.1"]
    if headers:
        args.append("-i")
    url = f"https://{domain}{path}" if path.startswith("/") else path
    output = command(*args, "-w", "\\n%{http_code}", url)
    body, status = output.rsplit("\n", 1)
    require(status == str(expected), f"{path} returned {status}")
    return body


def capacity(minimum):
    available = int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())[1]) // 1024
    require(available >= minimum, f"low memory: {available} MiB < {minimum} MiB")
    fetch("http://127.0.0.1:3100/api/health/ready")
    fetch("/api/health/ready", domain="www.zimage.store")


def inspect(kind, name):
    require(name and "\n" not in name, "expected exactly one Docker object")
    return json.loads(command("docker", kind, "inspect", name))[0]


def sql(query):
    return dc("exec", "-T", "db", "sh", "-ec",
              'exec psql -XqAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"', stdin=query)


def revision():
    require(sql("SHOW server_version_num;").startswith("18"), "unexpected PostgreSQL major")
    if sql("SELECT to_regclass('public.alembic_version');"):
        return sql("SELECT version_num FROM public.alembic_version;")
    require(sql("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE nspname NOT LIKE 'pg_%' AND nspname <> 'information_schema';") == "0",
            "unversioned nonempty database")
    return None


def verify_config():
    config = json.loads(dc("--profile", "migration", "config", "--format", "json"))
    services = config["services"]
    db, app, migrate = (services[name] for name in ("db", "app", "migrate"))
    require(config["name"] == PROJECT and set(services) == {"db", "app", "migrate"}
            and config["volumes"]["pgdata"]["name"] == VOLUME and config["volumes"]["pgdata"]["external"]
            and not db.get("ports") and not migrate.get("ports"), "unexpected project or database exposure")
    port, = app["ports"]
    require((port["host_ip"], str(port["published"]), port["target"]) == ("127.0.0.1", "18443", 8000),
            "unexpected UAT port mapping")
    require(app["image"] == migrate["image"] == os.environ["APP_IMAGE"], "unexpected app reference")
    db_env = db["environment"]
    roles = {db_env["POSTGRES_USER"]}
    for service in (app, migrate):
        url = urlsplit(service["environment"]["DATABASE_URL"])
        require(url.scheme == "postgresql+psycopg" and url.hostname == "db" and url.port in (None, 5432)
                and url.path == "/" + db_env["POSTGRES_DB"] and not url.query and not url.fragment
                and url.username and url.password and url.username not in roles, "unsafe database target or role")
        roles.add(url.username)
    require(re.fullmatch(r"(?:docker.io/library/)?postgres:18[\w.-]*@" + DIGEST, db["image"]),
            "pin the existing PostgreSQL 18 digest")
    # Never 'up' a new DB on a shared host, even if a named volume exists.
    container = inspect("container", dc("ps", "-aq", "db"))
    mounts = [m for m in container["Mounts"] if m["Destination"] == "/var/lib/postgresql"]
    require(len(mounts) == 1 and mounts[0].get("Name") == VOLUME
            and container["Image"] == inspect("image", db["image"])["Id"]
            and not container["HostConfig"]["PortBindings"], "unexpected database container")
    return container["State"]["Running"]


def verify_image(version):
    ref = os.environ["APP_IMAGE"]
    image = inspect("image", ref)
    env = dict(item.split("=", 1) for item in image["Config"]["Env"])
    fingerprint = hashlib.sha256(b"".join(p.read_bytes() for p in (Path(__file__), COMPOSE, SITE))).hexdigest()
    require(ref in image["RepoDigests"] and (image["Os"], image["Architecture"]) == ("linux", "amd64")
            and env["CURRENT_SHA"] == version["sha"] and env["TARGET_REV"] == REVISION
            and image["Config"]["Labels"]["io.jumoon.uat.host"] == fingerprint, "image or host mismatch")
    return fingerprint


def accept(version):
    container = inspect("container", dc("ps", "-q", "app"))
    expected = os.environ["APP_IMAGE"]
    require(container["State"]["Health"]["Status"] == "healthy"
            and container["Config"]["Image"] == expected
            and container["Image"] == inspect("image", expected)["Id"], "unexpected running app")
    require(json.loads(fetch("/admin-api/healthz")) ==
            {"version": version["sha"], "ready": True, "revision": REVISION}, "incorrect readiness")
    login = fetch("/login", headers=True)
    require("cache-control: no-store" in login.lower() and "/umi.js" in login, "login page mismatch")
    require("javascript" in fetch("/umi.js", headers=True).split("\n\n", 1)[0], "bad static asset")
    fetch("/umi.missing.js", 404)
    fetch("/admin-api/system/auth/get-permission-info", 401)
    fetch(f"http://{DOMAIN}/admin-api/", 403)
    require(revision() == REVISION, "incompatible schema")
    dc("exec", "-T", "app", "python", "-", stdin="""
from app.db import engine
from sqlalchemy import text
with engine.connect() as c:
    for table in ('iam_user', 'iam_session', 'finance_project', 'finance_request', 'finance_request_file'):
        for grant in ('SELECT','INSERT','UPDATE','DELETE'):
            if not c.scalar(text('select has_table_privilege(:t, :g)'), dict(t=table, g=grant)):
                raise RuntimeError('missing table privilege')
    if c.scalar(text("select exists(select from pg_sequences where schemaname='public' "
                     "and not has_sequence_privilege(format('%I.%I',schemaname,sequencename),'USAGE'))")):
        raise RuntimeError('missing sequence privilege')
""")
    capacity(128)


def switch(version):
    capacity(464)
    dc("up", "-d", "--no-deps", "--pull", "never", "--wait", "--wait-timeout", "120", "app", timeout=150)
    accept(version)


def save(current, previous):
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps({"current": dict(current, at=stamp), "previous": previous}) + "\n")
    temp.replace(STATE)


def deploy(candidate, state, repo, rollback=False):
    previous = state.get("current")
    target = repo + "@" + candidate["digest"]
    os.environ["APP_IMAGE"] = target
    running = bool(dc("ps", "--status", "running", "-q", "app"))
    require(running == bool(previous), "reconcile active app with versions.json before deploying")
    db_running = verify_config()
    require(not running or db_running, "app active without database")
    threshold = 128 if running else (464 if db_running else 720)
    capacity(threshold)
    require(shutil.disk_usage("/var/lib/docker").free >= 3 * 1024**3, "insufficient space")
    if previous:
        old_ref = repo + "@" + previous["digest"]
        os.environ["APP_IMAGE"] = old_ref
        verify_image(previous)
        accept(previous)
        os.environ["APP_IMAGE"] = target
        if target == old_ref:
            require(candidate["sha"] == previous["sha"], "incorrect duplicate request")
            print("Already serving", candidate["sha"])
            return
    if not rollback:
        command("docker", "pull", target, timeout=300)
    candidate = dict(candidate, config=verify_image(candidate), revision=REVISION)
    capacity(threshold)
    require(shutil.disk_usage("/var/lib/docker").free >= 3 * 1024**3, "insufficient space after pull")
    changed = False
    try:
        if not db_running:
            dc("start", "db")
            for _ in range(45):
                if inspect("container", dc("ps", "-q", "db"))["State"]["Health"]["Status"] == "healthy":
                    break
                time.sleep(2)
            else:
                raise RuntimeError("database readiness timed out")
            capacity(464)
        if revision() is None:
            marker = ROOT / "approved-empty-db"
            require(not previous and marker.is_file(), "unapproved empty database")
            marker.unlink()
            dc("--profile", "migration", "run", "--rm", "-T", "--no-deps", "migrate", timeout=120)
        require(revision() == REVISION, "unexpected database version; migrations blocked")
        changed = True
        if running:
            dc("stop", "app")
        switch(candidate)
        save(candidate, previous)
    except Exception:
        if changed:
            dc("stop", "app")
            if previous:
                os.environ["APP_IMAGE"] = old_ref
                require(revision() == REVISION, "cannot roll back incompatible schema")
                try:
                    switch(previous)
                    print("Restored", previous["sha"])
                except Exception:
                    dc("stop", "app")
                    raise
        if not db_running:
            dc("stop", "db")
        raise
    print("Accepted", candidate["sha"], candidate["digest"])


def main():
    os.umask(0o077)
    require(os.geteuid() == 0 and ROOT == Path(__file__).resolve().parent, "wrong host installation")
    require(ENV.stat().st_uid == 0 and ENV.stat().st_mode & 0o077 == 0, "insecure UAT env")
    os.environ.clear()
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", HOME="/root")
    with (ROOT / "release.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(STATE.read_text()) if STATE.exists() else {}
        repo = (ROOT / "repository").read_text().strip()
        require(re.fullmatch(REPO, repo), "invalid Shanghai repository")
        if sys.argv[1:] == ["--rollback"]:
            require(state.get("previous"), "no accepted rollback image")
            deploy(state["previous"], state, repo, rollback=True)
        else:
            require(len(sys.argv) == 1, "unknown action")
            deploy(request(sys.stdin.read(256)), state, repo)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Only expected validation messages are safe to send to Cloud Assistant.
        print("Release failed:", error if isinstance(error, RuntimeError) else type(error).__name__, file=sys.stderr)
        sys.exit(1)
