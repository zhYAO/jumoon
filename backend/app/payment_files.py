"""Immutable payment uploads and short-lived chunk reads."""
from contextlib import ExitStack
from hashlib import sha256
import re
from threading import Lock
from urllib.parse import quote

from fastapi import HTTPException, Request
from starlette.datastructures import UploadFile
from sqlalchemy import text
from starlette.responses import StreamingResponse

from app.db import open_database

CHUNK = 1024 * 1024
UPLOAD_LIMITS = dict(max_body_size=26 * CHUNK,
                     form_limits={"max_fields": 4, "max_files": 1, "max_part_size": 128 * 1024})
_active_readers: dict[int, int] = {}
_lock = Lock()


def acquire_reader(file_id):
    with _lock:
        _active_readers[file_id] = _active_readers.get(file_id, 0) + 1


def release_reader(file_id):
    with _lock:
        _active_readers[file_id] -= 1
        if not _active_readers[file_id]:
            del _active_readers[file_id]


def active_reader_ids() -> frozenset[int]:
    with _lock:
        return frozenset(_active_readers)


def cleanup_superseded_files(db, limit=5):
    candidates = db.scalars(text("""SELECT id FROM finance_file
        WHERE superseded_at <= now() - interval '1 hour' AND NOT (id = ANY(CAST(:active AS bigint[])))
        ORDER BY superseded_at,id LIMIT :limit FOR UPDATE SKIP LOCKED"""),
        {"active": list(active_reader_ids()), "limit": limit}).all()
    # Recheck under the row locks shared with download registration.
    expired = set(candidates) - active_reader_ids()
    if not expired:
        return 0
    return db.execute(text("DELETE FROM finance_file WHERE id=ANY(CAST(:ids AS bigint[]))"),
                      {"ids": list(expired)}).rowcount


async def check_file_fields(request: Request):
    allowed = {"attachment"} if request.method == "POST" else {"attachment", "receipt"}
    form = await request.form()
    for name, part in form.multi_items():
        if isinstance(part, UploadFile) and name not in allowed:
            raise HTTPException(422, "请核对上传的附件或付款凭证字段")


def inspect_file(upload, label):
    if upload is None:
        return None
    name = upload.filename or ""
    size = 0
    checksum = sha256()
    prefix = b""
    while block := upload.file.read(CHUNK):
        if size == 0:
            prefix = block[:16]
        size += len(block)
        if size > 25 * CHUNK:
            raise HTTPException(413, "文件不能超过 25 MiB")
        checksum.update(block)
    for magic, mime, extensions in (
        (b"%PDF-", "application/pdf", (".pdf",)),
        (bytes.fromhex("89504e470d0a1a0a"), "image/png", (".png",)),
        (bytes.fromhex("ffd8ff"), "image/jpeg", (".jpg", ".jpeg")),
    ):
        if prefix.startswith(magic) and name.lower().endswith(extensions) and len(name) <= 160 and "\x00" not in name:
            return dict(filename=name, media_type=mime, size_bytes=size, sha256=checksum.hexdigest())
    raise HTTPException(422, label + "：文件内容须与扩展名一致，并使用 PNG、JPG 或 PDF")


def store_file(db, rid, purpose, upload, meta):
    if upload is None:
        return
    key = {"rid": rid, "purpose": purpose}
    old = db.scalar(text("SELECT file_id FROM finance_request_file WHERE request_id=:rid AND purpose=:purpose"), key)
    fid = db.scalar(text("""INSERT INTO finance_file(filename,media_type,size_bytes,sha256)
        VALUES (:filename,:media_type,:size_bytes,:sha256) RETURNING id"""), meta)
    upload.file.seek(0)
    for i, block in enumerate(iter(lambda: upload.file.read(CHUNK), b"")):
        db.execute(text("INSERT INTO finance_file_chunk(file_id,chunk_index,content) VALUES (:id,:i,:block)"),
                   {"id": fid, "i": i, "block": block})
    db.execute(text("""INSERT INTO finance_request_file (request_id,purpose,file_id) VALUES (:rid,:purpose,:id)
        ON CONFLICT(request_id,purpose) DO UPDATE SET file_id=excluded.file_id"""), {**key, "id": fid})
    if old is not None:
        db.execute(text("UPDATE finance_file SET superseded_at=now() WHERE id=:id AND superseded_at IS NULL"), {"id": old})


def download_headers(name):
    fallback = re.sub(r'[^a-zA-Z0-9._ -]', '_', name)
    return {"Content-Disposition": f"""attachment; filename="{fallback}"; filename*=UTF-8''{quote(name, safe='')}""",
            "X-Content-Type-Options": "nosniff"}


def reader_lifetime():
    with ExitStack() as lifetime:
        yield lifetime


def file_download(request, file, lifetime):
    def chunks():
        for index in range(file.chunk_count):
            with open_database(request) as db:
                block = db.execute(text("""SELECT content FROM finance_file_chunk
                    WHERE file_id=:id AND chunk_index=:i"""), {"id": file.id, "i": index}).scalar_one()
            yield block

    acquire_reader(file.id)
    lifetime.callback(release_reader, file.id)
    return StreamingResponse(chunks(), media_type=file.media_type,
                             headers={**download_headers(file.filename), "Content-Length": str(file.size_bytes)})
