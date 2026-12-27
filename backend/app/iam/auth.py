import os
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from . import sessions
from .permissions import permission_info


def same_origin(request: Request):
    if request.method == "GET":
        return
    if (request.headers.get("origin") != os.environ["APP_ORIGIN"]
            or request.headers.get("x-jumoon-csrf") != "1"):
        raise HTTPException(403, "请求来源无效")


router = APIRouter(prefix=sessions.COOKIE_PATH, dependencies=[Depends(same_origin)])
dummy_hash = sessions.hasher.hash(os.urandom(32))


class Login(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


class ChangePassword(BaseModel):
    oldPassword: str = Field(min_length=1, max_length=1024)
    newPassword: str = Field(min_length=6, max_length=1024)


def signed_in(response: Response, db, user, session_id=None):
    payload, refresh = sessions.issue(db, user, session_id)
    db.commit()
    response.set_cookie(sessions.COOKIE, refresh, secure=True, httponly=True, samesite="lax",
                        max_age=int(sessions.SESSION_TTL.total_seconds()), path=sessions.COOKIE_PATH)
    return {"code": 0, "data": payload, "msg": ""}


@router.post("/login")
def login(data: Login, response: Response, db: Session = Depends(database)):
    """Lock the employee before checking credentials and updating the failure count."""
    user = db.execute(text("SELECT * FROM iam_user WHERE email=:email AND deleted_at IS NULL FOR UPDATE"),
                      {"email": data.email.strip().lower()}).one_or_none()
    if user and user.locked_until and user.locked_until > datetime.now(UTC):
        raise HTTPException(429, "登录暂受限制，请稍后再试")
    if not sessions.matches_password(user.password_hash if user else dummy_hash, data.password) or not user:
        if user:
            failures = 1 if user.locked_until else user.failed_attempts + 1
            db.execute(text("""
                UPDATE iam_user SET failed_attempts=:failures, locked_until=CASE
                    WHEN :failures >= 5 THEN now() + interval '5 minutes' ELSE NULL END WHERE id=:id
            """), {"failures": failures, "id": user.id})
            db.commit()
        raise HTTPException(401, "工作邮箱或密码错误")
    if not user.enabled:
        raise HTTPException(403, "账号已停用")
    db.execute(text("UPDATE iam_user SET failed_attempts=0, locked_until=NULL WHERE id=:id"),
               {"id": user.id})
    return signed_in(response, db, user)


@router.post("/refresh-token")
def refresh(request: Request, response: Response, db: Session = Depends(database)):
    cookie = request.cookies.get(sessions.COOKIE)
    if not cookie:
        raise HTTPException(401, "登录已过期，请重新登录")
    hashed = sessions.digest(cookie)
    user = db.execute(text("""
        SELECT u.* FROM iam_user u JOIN iam_session s ON s.user_id=u.id
        WHERE s.refresh_digest=:digest AND u.enabled FOR UPDATE OF u
    """), {"digest": hashed}).one_or_none()
    # Re-read under the employee lock; another tab may already have rotated the cookie.
    sid = db.scalar(text("""
        SELECT id FROM iam_session WHERE refresh_digest=:digest AND expires_at > now() FOR UPDATE
    """), {"digest": hashed}) if user else None
    if sid is None:
        raise HTTPException(401, "登录已过期，请重新登录")
    return signed_in(response, db, user, sid)


@router.get("/get-permission-info")
def permissions(request: Request, db: Session = Depends(database)):
    user = sessions.authenticate(db, request.headers.get("authorization", ""))
    return {"code": 0, "data": permission_info(db, user), "msg": ""}


@router.post("/change-password")
def change_password(data: ChangePassword, request: Request, response: Response, db: Session = Depends(database)):
    auth = request.headers.get("authorization", "")
    current = sessions.authenticate(db, auth)
    db.execute(text("SELECT id FROM iam_user WHERE id=:id FOR UPDATE"), {"id": current.id})
    user = sessions.authenticate(db, auth)
    if not user.must_change_password:
        raise HTTPException(403, "当前账号无需首次改密")
    if not sessions.matches_password(user.password_hash, data.oldPassword):
        raise HTTPException(400, "当前密码错误")
    if data.oldPassword == data.newPassword:
        raise HTTPException(400, "新密码须与临时密码不同")
    updated = db.execute(text("""
        UPDATE iam_user SET password_hash=:hash, must_change_password=false WHERE id=:id RETURNING *
    """), {"hash": sessions.hasher.hash(data.newPassword), "id": user.id}).one()
    sessions.revoke_all(db, user.id)
    return signed_in(response, db, updated)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(database)):
    # A lost rotation response can leave this tab with an older Cookie but a valid access token.
    cookie_digest = sessions.digest(request.cookies.get(sessions.COOKIE, ""))
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    access_digest = sessions.digest(token) if scheme.lower() == "bearer" and token else None
    db.execute(text("""
        DELETE FROM iam_session WHERE id=COALESCE(
            (SELECT id FROM iam_session WHERE refresh_digest=:cookie),
            (SELECT session_id FROM iam_access WHERE digest=:access AND expires_at > now())
        )
    """), {"cookie": cookie_digest, "access": access_digest})
    db.commit()
    response.delete_cookie(sessions.COOKIE, path=sessions.COOKIE_PATH, secure=True,
                           httponly=True, samesite="lax")
    return {"code": 0, "data": True, "msg": ""}
