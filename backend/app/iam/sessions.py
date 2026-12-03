import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

hasher = PasswordHasher()
COOKIE = "jumoon_refresh"
COOKIE_PATH = "/admin-api/system/auth"
SESSION_TTL = timedelta(days=14)
ACCESS_TTL = timedelta(minutes=15)


def digest(token: str):
    return hashlib.sha256(token.encode()).hexdigest()


def matches_password(encoded: str, plain: str):
    try:
        return hasher.verify(encoded, plain)
    except VerifyMismatchError:
        return False


def issue(db: Session, employee, session_id=None):
    """Create or rotate a session while keeping other tabs' short-lived access valid."""
    now = datetime.now(UTC)
    access = secrets.token_urlsafe(32)
    refresh = secrets.token_urlsafe(48)
    expires = now + ACCESS_TTL
    if session_id is None:
        session_id = uuid4()
        db.execute(text("""
            DELETE FROM iam_session WHERE user_id=:uid AND expires_at <= now()
        """), {"uid": employee.id})
        db.execute(text("""
            INSERT INTO iam_session(id,user_id,refresh_digest,expires_at)
            VALUES (:id,:uid,:digest,:expires)
        """), {"id": session_id, "uid": employee.id, "digest": digest(refresh), "expires": now + SESSION_TTL})
    else:
        db.execute(text("UPDATE iam_session SET refresh_digest=:digest WHERE id=:id"),
                   {"digest": digest(refresh), "id": session_id})
        db.execute(text("DELETE FROM iam_access WHERE session_id=:id AND expires_at <= now()"),
                   {"id": session_id})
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
