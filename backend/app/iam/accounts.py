"""Employee account mutations. Call within the authorized caller's transaction."""
from sqlalchemy import text
from sqlalchemy.orm import Session

from .sessions import hash_password, revoke_all


def reset_password(db: Session, user_id: int, temporary_password: str, *, password_hash: str | None = None):
    if not 6 <= len(temporary_password) <= 1024:
        raise ValueError("临时密码须为 6 至 1024 个字符")
    # UPDATE acquires the employee lock used by login and refresh until commit.
    updated = db.scalar(text("""
        UPDATE iam_user SET password_hash=:hash, must_change_password=true,
            failed_attempts=0, locked_until=NULL WHERE id=:uid RETURNING id
    """), {"uid": user_id, "hash": password_hash if password_hash is not None else hash_password(temporary_password)})
    if updated is None:
        raise LookupError("员工不存在")
    revoke_all(db, user_id)


def set_employee_enabled(db: Session, user_id: int, *, enabled: bool):
    """Re-enabling keeps credentials and session revocations intact."""
    updated = db.scalar(text("""
        UPDATE iam_user SET enabled=:enabled WHERE id=:uid RETURNING id
    """), {"uid": user_id, "enabled": enabled})
    if updated is None:
        raise LookupError("员工不存在")
    if not enabled:
        revoke_all(db, user_id)
