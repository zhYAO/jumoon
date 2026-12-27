"""Single-host UAT only. Preinstalled by the administrator, never fetched at runtime."""
import base64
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
from urllib.parse import urlencode, urlsplit


ROOT = Path("/opt/jumoon/uat")
ENV = ROOT.parent / ".env.uat"
COMPOSE = ROOT / "compose.uat.yaml"
SITE = Path("/etc/nginx/conf.d/uat.zimage.store.conf")
STATE = ROOT / "versions.json"
LEGACY_REVISION = "0018_business_deletion"
UPGRADE_FROM = {LEGACY_REVISION, "0019_project_creators", "0020_payment_import_matches"}
REVISION = "0021_import_creator_matches"
UPGRADE_APPROVAL = ROOT / "approved-0021"
DOMAIN = "uat.zimage.store"
PROJECT = "jumoon-uat"
VOLUME = "jumoon-uat_pgdata"
APP_LIMIT = 320  # MiB, one worker
START_MIN = APP_LIMIT + 144
SHA = r"[0-9a-f]{40}"
DIGEST = r"sha256:[0-9a-f]{64}"
REPO = r"[a-z0-9-]+\.cn-shanghai\.personal\.cr\.aliyuncs\.com/[a-z0-9_-]+/jumoon-backend"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*args, stdin=None, timeout=40):
    # Never echo Compose config, database URIs, or raw docker inspect output.
    result = subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=timeout)
    operation = args[8] if args[:2] == ("docker", "compose") else args[1]
    require(result.returncode == 0, f"{args[0]} {operation} failed ({result.returncode})")
    return result.stdout.strip()


def dc(*args, **kwargs):
    return command("docker", "compose", "-p", PROJECT, "--env-file", str(ENV), "-f", str(COMPOSE),
                   *args, **kwargs)


def request(raw):
    match = re.fullmatch(f"({SHA})\\n({DIGEST})\\n?", raw)
    require(match, "invalid release input")
    return {"sha": match[1], "digest": match[2]}


def parse_delivery(raw):
    version, _, grant = raw.removesuffix("\n").partition(".")
    require(len(raw) <= 8192 and re.fullmatch(r"[A-Za-z0-9_-]{100,7000}", grant),
            "missing or invalid sealed grant")
    return request(version), grant


def pull(target, sha, grant):
    """Use an in-memory bearer grant with the local Docker Engine. Never save it in Docker config."""
    raw = base64.urlsafe_b64decode(grant + "===")
    data = subprocess.run(["openssl", "cms", "-decrypt", "-binary", "-inform", "DER",
                           "-recip", str(ROOT / "pull.crt"), "-inkey", str(ROOT / "pull.key")],
                          input=raw, capture_output=True, timeout=10)
    require(data.returncode == 0, "could not open UAT grant")
    commit, ref, issued, token = json.loads(data.stdout)
    require(commit == sha and ref == target and -60 <= time.time() - issued <= 900,
            "wrong or expired UAT grant")
    repo, digest = target.split("@")
    auth = json.dumps({"serveraddress": repo.split("/")[0], "registrytoken": token}).encode()
    header = base64.urlsafe_b64encode(auth).decode()
    params = urlencode({"fromImage": repo, "tag": digest})
    result = command("curl", "-fsS", "--noproxy", "*", "--max-time", "295", "--unix-socket",
                     "/var/run/docker.sock", "-X", "POST", "-K", "-",
                     "http://localhost/v1.51/images/create?" + params,
                     stdin=f'header = "X-Registry-Auth: {header}"\n', timeout=300)
    events = [json.loads(line) for line in result.splitlines() if line]
    require(events and all("error" not in item and "errorDetail" not in item for item in events),
            "Docker rejected the pull; check the UAT registry and temporary grant")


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


class SharedHostAtRisk(RuntimeError):
    pass


def capacity(minimum):
    available = int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())[1]) // 1024
    if available < 128:
        raise SharedHostAtRisk("insufficient shared memory reserve")
    require(available >= minimum, f"low memory: {available} MiB < {minimum} MiB")
    try:
        fetch("http://127.0.0.1:3100/api/health/ready")
        fetch("/api/health/ready", domain="www.zimage.store")
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        raise SharedHostAtRisk("ZImage readiness failed") from error
    return available


def inspect(kind, name):
    require(name and "\n" not in name, "expected exactly one Docker object")
    return json.loads(command("docker", kind, "inspect", name))[0]


def releasable_mib(app_id):
    # Count only the current app's private dirty anonymous memory. Its lower
    # bound is the overlap of those two RSS subsets. Exclude shared/file cache.
    pid = inspect("container", app_id)["State"]["Pid"]
    try:
        rollup = Path(f"/proc/{pid}/smaps_rollup").read_text()
        kb = {k: int(v) for k, v in re.findall(r"^(Rss|Private_Dirty|Anonymous):\s+(\d+)", rollup, re.M)}
        overlap = kb["Private_Dirty"] + kb["Anonymous"] - kb["Rss"]
        return min(APP_LIMIT, max(0, overlap) // 1024)
    except (OSError, KeyError):
        return 0


def sql(query):
    return dc("exec", "-T", "db", "sh", "-ec",
              'exec psql -XqAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"', stdin=query)


def revision():
    require(re.fullmatch("18[0-9]{4}", sql("SHOW server_version_num;")), "unexpected PostgreSQL major")
    if sql("SELECT to_regclass('public.alembic_version');"):
        return sql("SELECT version_num FROM public.alembic_version;")
    require(sql("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE nspname NOT LIKE 'pg_%' AND nspname <> 'information_schema';") == "0",
            "unversioned nonempty database")
    return None


def check_cluster(volume_path):
    # An existing but empty volume would trigger postgres entrypoint initialization.
    data = Path(volume_path) / "18/docker"
    require((data / "PG_VERSION").is_file() and (data / "PG_VERSION").read_text().strip() == "18"
            and (data / "global/pg_control").is_file(), "PostgreSQL 18 cluster missing")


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
    limits = container["HostConfig"]
    require(limits["Memory"] == int(db["mem_limit"]) and limits["MemorySwap"] == int(db["memswap_limit"])
            and limits["NanoCpus"] == round(db["cpus"] * 1e9) and container["Config"]["Cmd"] == db["command"],
            "database limits differ from the approved configuration")
    env = dict(item.split("=", 1) for item in container["Config"]["Env"])
    require(all(env[k] == db_env[k] for k in ("POSTGRES_USER", "POSTGRES_DB"))
            and env["PGDATA"] == "/var/lib/postgresql/18/docker", "unexpected data directory or database")
    check_cluster(mounts[0]["Source"])
    if container["State"]["Running"]:
        require(container["State"]["Health"]["Status"] == "healthy", "database is not ready")
    return container["State"]["Running"]


def image_revision(version):
    # Only a previously accepted image can declare an older schema.
    expected = version.get("revision", REVISION)
    require(expected == REVISION or (expected in UPGRADE_FROM and version.get("config")),
            "unsupported recorded revision")
    return expected


def verify_image(version):
    ref = os.environ["APP_IMAGE"]
    image = inspect("image", ref)
    env = dict(item.split("=", 1) for item in image["Config"]["Env"])
    # Prior versions retain the configuration they were accepted with. Cloud input
    # contains only sha and digest, so new releases always check the installed files.
    fingerprint = version.get("config") or hashlib.sha256(
        b"".join(p.read_bytes() for p in (Path(__file__), COMPOSE, SITE))).hexdigest()
    require(ref in image["RepoDigests"] and (image["Os"], image["Architecture"]) == ("linux", "amd64")
            and env["CURRENT_SHA"] == version["sha"] and env["TARGET_REV"] == image_revision(version)
            and image["Config"]["Labels"]["io.jumoon.uat.host"] == fingerprint, "image or host mismatch")
    return fingerprint


def accept(version):
    expected_revision = image_revision(version)
    container = inspect("container", dc("ps", "-q", "app"))
    expected = os.environ["APP_IMAGE"]
    require(container["State"]["Health"]["Status"] == "healthy"
            and container["Config"]["Image"] == expected
            and container["Image"] == inspect("image", expected)["Id"], "unexpected running app")
    require(fetch("/__jumoon_uat_vhost").strip() == "jumoon-uat", "wrong UAT site")
    require(json.loads(fetch("/admin-api/healthz")) ==
            {"version": version["sha"], "ready": True, "revision": expected_revision}, "incorrect readiness")
    login = fetch("/login", headers=True)
    require("cache-control: no-store" in login.lower() and "/umi.js" in login, "login page mismatch")
    require("javascript" in fetch("/umi.js", headers=True).split("\n\n", 1)[0], "bad static asset")
    fetch("/umi.missing.js", 404)
    require(json.loads(fetch("/admin-api/system/auth/get-permission-info", 401))["code"] == 401,
            "unexpected anonymous response")
    fetch(f"http://{DOMAIN}/admin-api/", 403)
    require(revision() == expected_revision, "incompatible schema")
    dc("exec", "-T", "app", "python", "-", stdin="""
from app.db import engine
from sqlalchemy import text
with engine.connect() as c:
    if c.scalar(text("select rolsuper or rolcreatedb or rolcreaterole or has_schema_privilege('public','CREATE') "
                     "from pg_roles where rolname = current_user")):
        raise RuntimeError('overprivileged application role')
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
    available = capacity(START_MIN)
    print(f"Before app start: {available} MiB available")
    dc("up", "-d", "--no-deps", "--pull", "never", "--wait", "--wait-timeout", "120", "app", timeout=150)
    accept(version)


def save(current, previous):
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps({"current": dict(current, at=stamp), "previous": previous}) + "\n")
    temp.replace(STATE)


def deploy(candidate, state, repo, rollback=False, *, grant=None):
    previous = state.get("current")
    target = repo + "@" + candidate["digest"]
    os.environ["APP_IMAGE"] = target
    app_id = dc("ps", "--status", "running", "-q", "app")
    running = bool(app_id)
    upgrade = bool(previous and image_revision(previous) in UPGRADE_FROM and not rollback)
    if upgrade:
        require(UPGRADE_APPROVAL.is_file() and UPGRADE_APPROVAL.read_text().strip() == candidate["sha"],
                "0021 upgrade requires explicit approval for the merge SHA")
    if rollback:
        require(previous and image_revision(candidate) == image_revision(previous),
                "cross-revision rollback blocked")
    # A failed first startup after an upgrade may be retried with an explicitly approved image.
    resume = upgrade and not running
    require(running == bool(previous) or (rollback and previous) or resume,
            "reconcile active app with versions.json before deploying")
    db_running = verify_config()
    require(not running or db_running, "app active without database")
    if resume:
        require(db_running and revision() == REVISION, "manual reconciliation required")
    threshold = 128 if running else (START_MIN if db_running else 720)
    capacity(threshold)
    require(shutil.disk_usage("/var/lib/docker").free >= 3 * 1024**3, "insufficient space")
    if previous:
        old_ref = repo + "@" + previous["digest"]
        os.environ["APP_IMAGE"] = old_ref
        verify_image(previous)
        if not rollback and not resume:
            accept(previous)
        os.environ["APP_IMAGE"] = target
        if target == old_ref:
            require(candidate["sha"] == previous["sha"], "incorrect duplicate request")
            print("Already serving", candidate["sha"])
            return
    if not rollback:
        pull(target, candidate["sha"], grant)
    candidate = dict(candidate, config=verify_image(candidate), revision=image_revision(candidate))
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
            capacity(START_MIN)
        if revision() is None:
            marker = ROOT / "approved-empty-db"
            require(not previous and marker.is_file(), "unapproved empty database")
            marker.unlink()
            dc("--profile", "migration", "run", "--rm", "-T", "--no-deps", "migrate", timeout=120)
        expected = image_revision(previous) if upgrade and not resume else image_revision(candidate)
        require(revision() == expected, "unexpected database version; migrations blocked")
        if running:
            # The old worker is stopped before the next one starts. Recheck
            # actual available memory without any estimate in switch().
            reclaim = releasable_mib(app_id)
            available = capacity(START_MIN - reclaim)
            print(f"Before app stop: {available} MiB available, {reclaim} MiB releasable")
        changed = True
        if running:
            dc("stop", "app")
        if upgrade and not resume:
            capacity(START_MIN)
            dc("--profile", "migration", "run", "--rm", "-T", "--no-deps", "--pull", "never",
               "migrate", "alembic", "upgrade", REVISION, timeout=120)
            require(revision() == REVISION, "0021 migration failed")
        switch(candidate)
        save(candidate, previous)
    except SharedHostAtRisk:
        # Never restart a second version while the co-hosted service is at risk.
        dc("stop", "app", "db")
        raise
    except Exception:
        if changed:
            dc("stop", "app")
            if previous:
                os.environ["APP_IMAGE"] = old_ref
                require(revision() == image_revision(previous),
                        "database upgraded; old image blocked, retry approved 0021 release")
                try:
                    switch(previous)
                    print("Restored", previous["sha"])
                except SharedHostAtRisk:
                    dc("stop", "app", "db")
                    raise
                except Exception:
                    dc("stop", "app")
                    raise
        if not db_running:
            dc("stop", "db")
        raise
    if upgrade:
        UPGRADE_APPROVAL.unlink(missing_ok=True)
    print("Accepted", candidate["sha"], candidate["digest"])


def main():
    os.umask(0o077)
    require(os.geteuid() == 0 and ROOT == Path(__file__).resolve().parent, "wrong host installation")
    require(ENV.stat().st_uid == 0 and ENV.stat().st_mode & 0o077 == 0, "insecure UAT env")
    os.environ.clear()
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", HOME="/root")
    with (ROOT / "release.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("another UAT release is in progress") from None
        state = json.loads(STATE.read_text()) if STATE.exists() else {}
        repo = (ROOT / "repository").read_text().strip()
        require(re.fullmatch(REPO, repo), "invalid Shanghai repository")
        if sys.argv[1:] == ["--rollback"]:
            require(state.get("previous"), "no accepted rollback image")
            deploy(state["previous"], state, repo, rollback=True)
        else:
            require(len(sys.argv) == 1, "unknown action")
            version, grant = parse_delivery(sys.stdin.read(8193))
            deploy(version, state, repo, grant=grant)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Only expected validation messages are safe to send to Cloud Assistant.
        print("Release failed:", error if isinstance(error, RuntimeError) else type(error).__name__, file=sys.stderr)
        sys.exit(1)
