"""Exercise the real development command and its API proxy on a clean runner."""
import os
import signal
import socket
import subprocess
import time
from http.client import HTTPConnection


def check(path, expected):
    conn = HTTPConnection("localhost", 7788, timeout=3)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        content_type = response.headers.get_content_type()
        return response.status == expected and content_type
    except OSError:
        return None
    finally:
        conn.close()


# Refuse to mistake another checkout's server for this process.
for host, port in (("localhost", 7788), ("127.0.0.1", 8000)):
    try:
        with socket.create_connection((host, port), timeout=1):
            raise SystemExit(f"Port {port} already occupied")
    except ConnectionRefusedError:
        pass

env = dict(os.environ, PORT="7788", APP_ORIGIN="http://localhost:7788", BROWSER="none")
process = subprocess.Popen(["pnpm", "dev:all"], env=env, start_new_session=True)
try:
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise SystemExit(f"dev:all exited early ({process.returncode})")
        if (check("/login", 200) == "text/html" and
                check("/admin-api/system/auth/get-permission-info", 401) == "application/json"):
            print("dev:all OK: /login 200, API proxy 401 JSON")
            break
        time.sleep(2)
    else:
        raise SystemExit("dev:all readiness timed out")
finally:
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=20)
