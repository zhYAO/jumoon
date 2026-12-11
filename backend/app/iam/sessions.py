import hashlib
import logging
import os
import secrets
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from threading import BoundedSemaphore, Lock
from time import monotonic
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import engine
from app.payment_files import cleanup_superseded_files

hasher = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
concurrency = int(os.getenv("ARGON2_CONCURRENCY", "4"))
if concurrency < 1:
    raise ValueError("ARGON2_CONCURRENCY must be positive")
_hash_slots = BoundedSemaphore(concurrency)
_cleanup_lock = Lock()
_next_cleanup = 0.0
COOKIE = "jumoon_refresh"
COOKIE_PATH = "/admin-api/system/auth"
SESSION_TTL = timedelta(days=14)
ACCESS_TTL = timedelta(minutes=15)


def digest(token: str):
    return hashlib.sha256(token.encode()).hexdigest()


@contextmanager
def hash_slot():
    if not _hash_slots.acquire(timeout=5):
        raise HTTPException(429, "当前登录人数较多，请稍后再试")
    try:
        yield
    finally:
        _hash_slots.release()


def hash_password(plain: str) -> str:
    with hash_slot():
        return hasher.hash(plain)


def verify_password(encoded: str, plain: str) -> tuple[bool, bool]:
    with hash_slot():
        try:
            hasher.verify(encoded, plain)
        except VerifyMismatchError:
            return False, False
        return True, hasher.check_needs_rehash(encoded)


def matches_password(encoded: str, plain: str):
    return verify_password(encoded, plain)[0]


def maybe_cleanup_expired():
    global _next_cleanup
    if not _cleanup_lock.acquire(blocking=False):
        return
    try:
        if monotonic() < _next_cleanup:
            return
        _next_cleanup = monotonic() + 600
        with Session(engine) as cleanup_db, cleanup_db.begin():
            cleanup_db.execute(text("""
                DELETE FROM iam_access WHERE digest IN (
                    SELECT a.digest FROM iam_access a JOIN iam_session s ON s.id=a.session_id
                    WHERE a.expires_at <= now() OR s.expires_at <= now()
                    ORDER BY a.expires_at LIMIT 500 FOR UPDATE OF a SKIP LOCKED)
            """))
            # Leave sessions with remaining tokens for the next batch: cascading
            # their deletion here would bypass the 500-access-row limit.
            cleanup_db.execute(text("""
                DELETE FROM iam_session WHERE id IN (
                    SELECT s.id FROM iam_session s WHERE s.expires_at <= now()
                      AND NOT EXISTS (SELECT 1 FROM iam_access a WHERE a.session_id=s.id)
                    ORDER BY s.expires_at LIMIT 500 FOR UPDATE OF s SKIP LOCKED)
            """))
            cleanup_superseded_files(cleanup_db, limit=5)
    except Exception:
        logging.getLogger(__name__).exception("过期数据清理失败")
    finally:
        _cleanup_lock.release()


def issue(db: Session, employee, session_id=None):
    """Create or rotate a session while keeping other tabs' short-lived access valid."""
    now = datetime.now(UTC)
    access = secrets.token_urlsafe(32)
    refresh = secrets.token_urlsafe(48)
    expires = now + ACCESS_TTL
    if session_id is None:
        session_id = uuid4()
        db.execute(text("""
            INSERT INTO iam_session(id,user_id,refresh_digest,expires_at)
            VALUES (:id,:uid,:digest,:expires)
        """), {"id": session_id, "uid": employee.id, "digest": digest(refresh), "expires": now + SESSION_TTL})
    else:
        db.execute(text("UPDATE iam_session SET refresh_digest=:digest WHERE id=:id"),
                   {"digest": digest(refresh), "id": session_id})
    db.execute(text("INSERT INTO iam_access VALUES (:digest,:id,:expires)"),
               {"digest": digest(access), "id": session_id, "expires": expires})
    return {"accessToken": access, "expiresTime": expires.isoformat(),
            "sessionId": str(session_id), "mustChangePassword": employee.must_change_password}, refresh


def authenticate(db: Session, authorization: str):
    scheme, _, token = authorization.partition(" ")
    row = db.execute(text("""
        SELECT u.*, s.id AS session_id FROM iam_access a
        JOIN iam_session s ON s.id=a.session_id JOIN iam_user u ON u.id=s.user_id
        WHERE a.digest=:digest AND a.expires_at > now() AND s.expires_at > now() AND u.enabled
    """), {"digest": digest(token)}).one_or_none() if scheme.lower() == "bearer" and token else None
    if row is None:
        raise HTTPException(401, "登录已过期，请重新登录")
    return row


def revoke_all(db: Session, user_id: int):
    """Account mutations call this in the same transaction, after locking the employee."""
    db.execute(text("DELETE FROM iam_session WHERE user_id=:uid"), {"uid": user_id})
