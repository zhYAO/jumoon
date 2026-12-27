import gzip
import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import request_metadata
from app.portal import Portal


def portal(directory):
    app = FastAPI()
    app.middleware("http")(request_metadata)
    app.mount("/", Portal(directory))
    return TestClient(app)


@pytest.mark.parametrize(("filename", "mime"), [
    ("umi.js", "javascript"), ("umi.css", "text/css"), ("currency-flags/CNY.svg", "image/svg+xml"),
])
def test_build_assets_revalidate_separate_representations(tmp_path, filename, mime):
    path = tmp_path / filename
    path.parent.mkdir(exist_ok=True)
    raw = b"test data" * 1024
    path.write_bytes(raw)
    compressed = gzip.compress(raw)
    (tmp_path / (filename + ".gz")).write_bytes(compressed)
    client = portal(tmp_path)
    url = "/" + filename
    res = client.get(url, headers={"Accept-Encoding": "br, GZip;q=0.5"})
    assert res.status_code == 200 and res.content == raw
    assert res.headers["content-encoding"] == "gzip" and mime in res.headers["content-type"]
    assert res.headers["cache-control"] == "public, no-cache"
    assert res.headers["vary"] == "Accept-Encoding"
    etag = res.headers["etag"]
    for encoding in ("", "br", "identity", "gzip;q=0, *;q=1"):
        plain = client.get(url, headers={"Accept-Encoding": encoding, "If-None-Match": etag})
        assert plain.content == raw and "content-encoding" not in plain.headers
        assert plain.headers["etag"] != etag
    head = client.head(url, headers={"Accept-Encoding": "gzip"})
    assert not head.content and int(head.headers["content-length"]) == len(compressed)
    assert head.headers["etag"] == etag
    cached = client.get(url, headers={"Accept-Encoding": "gzip", "If-None-Match": "W/" + etag})
    assert cached.status_code == 304 and not cached.content
    for key in ("etag", "cache-control", "vary"):
        assert cached.headers[key] == res.headers[key]
    partial = client.get(url, headers={"Range": "bytes=0-3", "Accept-Encoding": "gzip"})
    assert partial.status_code == 206 and partial.content == raw[:4]
    assert client.get(url + ".gz").status_code == 404


def test_shell_and_api_never_cached_and_rollback_uses_content(tmp_path):
    (tmp_path / "index.html").write_text("shell")
    script = tmp_path / "umi.js"
    script.write_text("v2")
    client = portal(tmp_path)
    for path in ("/", "/index.html", "/login", "/finance/payments"):
        result = client.get(path)
        assert result.text == "shell" and result.headers["cache-control"] == "no-store"
    for path in ("/admin-api/unknown", "/missing.js"):
        result = client.get(path)
        assert result.status_code == 404 and result.headers["cache-control"] == "no-store"
    previous = client.get("/umi.js")
    script.write_text("v1")
    os.utime(script, (1, 1))
    result = portal(tmp_path).get("/umi.js", headers={
        "If-None-Match": previous.headers["etag"], "If-Modified-Since": "Wed, 21 Oct 2015 07:28:00 GMT",
    })
    assert result.text == "v1" and result.headers["etag"] != previous.headers["etag"]
