"""Serve the read-only Umi build. Fixed filenames must revalidate on every release or rollback."""
from hashlib import file_digest
from pathlib import Path

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse
from starlette.staticfiles import NotModifiedResponse, StaticFiles


def accepts_gzip(headers):
    wildcard = False
    for value in headers.getlist("accept-encoding"):
        for item in value.lower().split(","):
            coding, _, params = item.strip().partition(";")
            try:
                allowed = not params or 0 < float(params.strip().removeprefix("q=")) <= 1
            except ValueError:
                allowed = False
            if coding.strip() == "gzip":
                return allowed
            if coding.strip() == "*":
                wildcard = allowed
    return wildcard


class Portal(StaticFiles):
    def __init__(self, directory):
        super().__init__(directory=directory)
        # Hash the actual representation once per image startup, never per request.
        self.assets = {}
        for path in Path(directory).resolve().rglob("*"):
            if path.suffix not in {".js", ".css", ".svg", ".gz"} or path.is_symlink() or not path.is_file():
                continue
            with path.open("rb") as stream:
                self.assets[path] = (path.stat(), '"' + file_digest(stream, "sha256").hexdigest() + '"')

    async def get_response(self, path, scope):
        if scope["path"].split("/", 2)[1] == "admin-api" or path.endswith(".gz"):
            raise HTTPException(404)
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or "." in Path(path).name:
                raise
            return await super().get_response("index.html", scope)

    def file_response(self, full_path, stat_result, scope, status_code=200):
        path = Path(full_path)
        if path not in self.assets:
            return super().file_response(full_path, stat_result, scope, status_code)
        request = Headers(scope=scope)
        headers = {"Cache-Control": "public, no-cache", "Vary": "Accept-Encoding"}
        compressed = path.with_name(path.name + ".gz")
        if compressed in self.assets and "range" not in request and accepts_gzip(request):
            path = compressed
            headers["Content-Encoding"] = "gzip"
        stat, headers["ETag"] = self.assets[path]
        # Ignore modification times. A rollback can replace a file with an older one.
        if self.is_not_modified(Headers(headers), request):
            return NotModifiedResponse(Headers(headers))
        response = FileResponse(path, stat_result=stat, headers=headers, status_code=status_code)
        del response.headers["last-modified"]
        return response
