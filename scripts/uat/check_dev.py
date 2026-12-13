"""Exercise the real development command and its API proxy on a clean runner."""
import os
import signal
import socket
import subprocess
import tempfile
import time
from http.client import HTTPConnection


def probe(path, accept):
    conn = HTTPConnection("localhost", 7788, timeout=3)
    try:
        # Umi only serves the SPA entry to HTML-capable requests.
        conn.request("GET", path, headers={"Accept": accept})
        response = conn.getresponse()
        response.read()
        return response.status, response.headers.get_content_type()
    except OSError:
        return None
    finally:
        conn.close()


def ports_released():
    for host, port in (("localhost", 7788), ("127.0.0.1", 8000)):
        try:
            with socket.create_connection((host, port), timeout=1):
                return False
        except ConnectionRefusedError:
            pass
    return True


if not ports_released():
    raise SystemExit("Port 7788 or 8000 already occupied")

env = dict(os.environ, PORT="7788", APP_ORIGIN="http://localhost:7788", BROWSER="none")
log = tempfile.TemporaryFile(mode="w+")
process = subprocess.Popen(["pnpm", "dev:all"], env=env, start_new_session=True,
                           stdout=log, stderr=subprocess.STDOUT)
ready = False
try:
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise SystemExit(f"dev:all exited early ({process.returncode})")
        page = probe("/login", "text/html")
        api = probe("/admin-api/system/auth/get-permission-info", "application/json")
        if page == (200, "text/html") and api == (401, "application/json"):
            ready = True
            break
        time.sleep(2)
    else:
        raise SystemExit(f"dev:all readiness timed out: login={page} api={api}")
finally:
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=20)
    if not ready:
        log.seek(0)
        print(log.read()[-6000:])
    log.close()

for _ in range(50):
    if ports_released():
        print("dev:all OK: /login 200, API proxy 401 JSON, ports released")
        break
    time.sleep(0.2)
else:
    raise SystemExit("dev:all did not release both ports")
