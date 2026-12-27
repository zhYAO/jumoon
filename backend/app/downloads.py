"""Transport for already authorized files. Existing clients expect a JSON envelope."""
import base64
from urllib.parse import quote

from fastapi import Response


def encoded_file(name, media_type, content):
    return {"name": name, "type": media_type, "content": base64.b64encode(content).decode()}


def download_response(name, media_type, content, *, binary):
    if not binary:
        return {"code": 0, "data": encoded_file(name, media_type, content), "msg": ""}
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(name, safe=""),
        "X-Content-Type-Options": "nosniff",
    })
