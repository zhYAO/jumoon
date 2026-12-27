"""Synthetic data only. Run in the app image on the private smoke network."""
import base64
import gzip
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import io
import json
import os
import re
import secrets
import ssl
from http.cookies import SimpleCookie
from uuid import uuid4

from openpyxl import load_workbook
from PIL import Image

from app.payment_workbook import workbook

TLS = ssl.create_default_context(cafile="/tmp/ca.pem")
AUTH = "/admin-api/system/auth/"
PAY = "/admin-api/finance/requests"
EXCEL = "/admin-api/finance/excel/"


def request(path, method="GET", body=None, status=200, headers=None):
    conn = http.client.HTTPSConnection("portal", context=TLS, timeout=45)
    try:
        payload = json.dumps(body).encode() if body is not None else None
        conn.request(method, path, payload, headers or {})
        resp = conn.getresponse()
        assert resp.status == status, (method, path, resp.status, status)
        return resp.headers, resp.read()
    finally:
        conn.close()


class Employee:
    def __init__(self, email, password):
        self.headers = {"Content-Type": "application/json", "Origin": "https://uat.zimage.store",
                        "X-Jumoon-CSRF": "1"}
        self.api(AUTH + "login", {"email": email, "password": password})
        self.api(AUTH + "change-password", {"oldPassword": password, "newPassword": secrets.token_hex(16)})
        self.headers.pop("Authorization")
        self.api(AUTH + "refresh-token", {})
        assert self.api(AUTH + "get-permission-info")["user"]["email"] == email

    def api(self, path, body=None, method=None, status=200):
        headers, raw = request(path, method or ("POST" if body is not None else "GET"),
                               body, status, self.headers)
        if status != 200:
            return
        result = json.loads(raw)
        assert result["code"] == 0, path
        data = result["data"]
        if "Set-Cookie" in headers:
            cookie = SimpleCookie(headers["Set-Cookie"])["jumoon_refresh"]
            assert cookie["secure"] and cookie["httponly"] and cookie["samesite"].lower() == "lax"
            self.headers["Cookie"] = "jumoon_refresh=" + cookie.value
            self.headers["Authorization"] = "Bearer " + data["accessToken"]
        return data


assert os.getuid() != 0
assert json.loads(request("/admin-api/healthz")[1]) == {
    "ready": True, "version": os.environ["EXPECTED_SHA"], "revision": "0021_import_creator_matches"}
assert request("/__jumoon_uat_vhost")[1].strip() == b"jumoon-uat"
head, page = request("/login")
assert head["Cache-Control"] == "no-store" and request("/finance/payments")[1] == page
assets = re.findall(rb'src="(/[^"]+\.js)"', page)
assert assets and any(path == b"/umi.js" for path in assets)
for path in assets:
    headers, content = request(path.decode())
    assert "javascript" in headers["Content-Type"] and content and headers["Cache-Control"] == "public, no-cache"
    compressed, raw = request(path.decode(), headers={"Accept-Encoding": "gzip"})
    assert compressed["Content-Encoding"] == "gzip" and gzip.decompress(raw) == content
    assert "Accept-Encoding" in compressed["Vary"] and compressed["ETag"] != headers["ETag"]
    cached, empty = request(path.decode(), status=304, headers={
        "Accept-Encoding": "gzip", "If-None-Match": compressed["ETag"]})
    assert not empty and cached["ETag"] == compressed["ETag"]
for path, kind in (("/favicon.ico", "ICO"), ("/favicon.png", "PNG")):
    with Image.open(io.BytesIO(request(path)[1])) as icon:
        icon.load()
        assert icon.format == kind and min(icon.size) >= 16
for url in ("/umi.missing.js", "/missing.css", "/umi.js.gz", "/admin-api/unknown"):
    request(url, status=404)
assert request(AUTH + "get-permission-info", status=401)[0]["Cache-Control"] == "no-store"
plain = http.client.HTTPConnection("portal", timeout=5)
plain.request("GET", "/admin-api/")
assert plain.getresponse().status == 403
plain.close()
print("HTTPS verified: version, SPA, JS, 404, 401 and cleartext API 403")


def queued_login(_):
    headers, body = request(AUTH + "login", "POST",
                            {"email": "admin@example.invalid", "password": os.environ["TEST_PASSWORD"]},
                            headers={"Content-Type": "application/json", "Origin": "https://uat.zimage.store",
                                     "X-Jumoon-CSRF": "1"})
    assert "Set-Cookie" in headers and json.loads(body)["code"] == 0


with ThreadPoolExecutor(max_workers=5) as pool:
    list(pool.map(queued_login, range(5)))
print("Login queue: five concurrent requests signed in without a manual retry")

# Wait for Nginx to admit the first request before testing the shared one-at-a-time limit.
pending = http.client.HTTPSConnection("portal", context=TLS, timeout=10)
try:
    pending.request("POST", AUTH + "login", headers={
        "Content-Type": "application/json", "Content-Length": "2", "Expect": "100-continue",
        "Origin": "https://uat.zimage.store", "X-Jumoon-CSRF": "1"})
    assert pending.sock.recv(1024).startswith(b"HTTP/1.1 100 Continue")
    headers, busy = request(EXCEL + "export?view=all", status=429)
    assert headers["Retry-After"] == "3" and "稍后重试" in json.loads(busy)["msg"]
    request("/admin-api/healthz")
    pending.send(b"{}")
    assert pending.getresponse().status == 422
finally:
    pending.close()

admin = Employee("admin@example.invalid", os.environ["TEST_PASSWORD"])
print("Concurrent heavy requests: 429 with retry hint, health live, subsequent login OK")
roles = admin.api("/admin-api/system/role/list-all-simple?assignable=true")
operator_id = next(r["id"] for r in roles if r["code"] == "operator")
pw = secrets.token_hex(16)
email = "operator@example.invalid"
uid = admin.api("/admin-api/system/user/create", {
    "email": email, "password": pw, "nickname": "UAT", "roleIds": [operator_id], "status": 0})
employee = Employee(email, pw)
project = admin.api("/admin-api/project/create", {"name": "Smoke test", "creatorNames": ["UAT"], "requestId": str(uuid4())})
assert admin.api("/admin-api/project/page")["total"] == 1
assert employee.api(f"{PAY}/project-creators?projectId={project}") == ["UAT"]


def image_fixture():
    # Keep the same 6 MiB round trip with a valid PNG cooperation screenshot.
    pixel = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
    return pixel + os.urandom(6 * 1024**2 - len(pixel))


raw = image_fixture()
payment = dict(projectId=project, creatorName="UAT", payeeName="UAT", amount="18.25", currency="USD", method="Wise",
               payeeInfo="synthetic", requestId=str(uuid4()),
               attachment={"name": "sample.png", "content": base64.b64encode(raw).decode()})
rid = admin.api(PAY + "/create", payment)
assert admin.api(PAY + "/create", payment) == rid
item = f"{PAY}/{rid}"
download = admin.api(item + "/file/cooperation")
assert base64.b64decode(download["content"], validate=True) == raw
headers, image = request(item + "/file/cooperation?binary=true", headers=admin.headers)
assert headers["Cache-Control"] == "no-store" and headers["Content-Type"] == "image/png" and image == raw
del image
print("Attachment exact match:", len(raw), "bytes, sha256", hashlib.sha256(raw).hexdigest())
admin.api(item + "/action", dict(action="approve", version=1, requestId=str(uuid4())), "PUT")
paid = dict(action="pay", version=2, requestId=str(uuid4()), paidAt="2026-01-01T02:00:00Z")
assert admin.api(item + "/action", paid, "PUT") == admin.api(item + "/action", paid, "PUT") == rid
print("Project, approval and idempotent payment OK")

row = dict(project="Smoke test", applicant=email, creatorName="UAT",
           amount="12.27", currency="USD", method="Bank", state="pending", payeeInfo="test")
sample = workbook("Sample", [row])
upload = {k: sample[k] for k in ("name", "content")}
employee.api(EXCEL + "preview", upload, status=403)
assert admin.api(EXCEL + "preview", upload)[0]["outcome"] == "pending"
for expected in ("pending", "skip"):
    assert admin.api(EXCEL + "confirm", dict(upload, rows=[2]))[0]["outcome"] == expected
export = admin.api(EXCEL + "export?view=all")
book = load_workbook(io.BytesIO(base64.b64decode(export["content"])))
rows = list(book.active.values)[1:]
assert book.sheetnames == ["数据表"] and book.active.max_column == 20
assert sorted(r[5] for r in rows) == [12.27, 18.25]
assert next(r for r in rows if r[5] == 18.25)[17].strftime("%F %T") == "2026-01-01 10:00:00"
temporary = secrets.token_hex(16)
admin.api("/admin-api/system/user/update-password", dict(id=uid, password=temporary), "PUT")
employee.api(AUTH + "get-permission-info", status=401)
employee.api(AUTH + "refresh-token", {}, status=401)
print("Excel preview, deduplication, export, Beijing time, permissions and revocation OK")

# Reading and writing a large JSON body can leave memory in the allocator.
# Use new rows (not idempotent replays), concurrent reads, then a password hash.
del download
with ThreadPoolExecutor(max_workers=4) as readers:
    for batch in range(3):
        for _ in range(3):
            raw = image_fixture()
            payment.update(requestId=str(uuid4()), attachment={
                "name": "sample.png", "content": base64.b64encode(raw).decode()})
            created = admin.api(PAY + "/create", payment)
            assert created != rid
            queries = [readers.submit(admin.api, path) for path in (
                "/admin-api/project/page", PAY + "/page?view=all",
                "/admin-api/finance/summary", AUTH + "get-permission-info")]
            content = admin.api(f"{PAY}/{created}/file/cooperation")["content"]
            assert base64.b64decode(content, validate=True) == raw
            del content
            for query in queries:
                query.result()
        print("6 MiB round trips before re-login:", 3 * (batch + 1), flush=True)
        assert employee.api(AUTH + "login", {"email": email, "password": temporary})["mustChangePassword"]
        request(AUTH + "logout", "POST", {}, headers=employee.headers)
print("Post-attachment login OK")

# Exercise the same endpoints through Nginx, in the isolated stack only.
admin.api(f"/admin-api/project/delete?id={project}", method="DELETE", status=409)
assert admin.api(item+"?version=3", method="DELETE")
assert admin.api("/admin-api/finance/summary")["count"] == 0
assert admin.api("/admin-api/finance/paid-page")["total"] == 0
admin.api(item, status=404)
admin.api(item+"/file/cooperation", status=404)
unused = admin.api("/admin-api/project/create", {"name": "Delete smoke", "requestId": str(uuid4())})
assert admin.api(f"/admin-api/project/delete?id={unused}", method="DELETE")
assert admin.api("/admin-api/project/page")["total"] == 1
print("Deletion, linked project guard, payment totals and attachment visibility OK")
