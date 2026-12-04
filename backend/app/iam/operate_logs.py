"""Read employee audit events, including legacy entries with only account IDs."""
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from .permissions import AUDIT_QUERY, permission_info
from .sessions import authenticate

router = APIRouter(prefix="/admin-api/system/operate-log")
ACTIONS = {"system:user:create": "新建用户", "system:user:delete": "删除用户", "system:user:update": "编辑用户",
           "system:user:assign-role": "调整员工角色", "system:user:update-password": "重置密码",
           "system:user:update-status": "调整员工状态"}
SOURCE = """FROM iam_operation_log l LEFT JOIN iam_user a ON a.id=l.actor_id
            LEFT JOIN iam_user t ON t.id=l.target_id"""
ACTOR = "coalesce(l.actor_email,a.email,'员工 #' || l.actor_id)"
COLUMNS = f"""l.id,l.created_at,l.action,l.result_code,l.user_ip,{ACTOR} AS actor,
              coalesce(l.actor_nickname,a.nickname) AS nickname,l.actor_nickname IS NULL AS legacy_nickname,
              coalesce(l.target_email,t.email,'员工 #' || l.target_id) AS target"""


def audit_reader(request: Request, db: Session = Depends(database)):
    user = authenticate(db, request.headers.get("authorization", ""))
    if AUDIT_QUERY not in permission_info(db, user)["permissions"]:
        raise HTTPException(403, "仅超级管理员和管理员可以查看操作日志")


def event(row):
    return {"id": row.id, "userEmail": row.actor, "userNickname": row.nickname,
            "nicknameFromProfile": row.legacy_nickname and row.nickname is not None, "target": row.target, "module": "用户管理",
            "actionName": ACTIONS.get(row.action, row.action), "userIp": row.user_ip,
            "resultCode": row.result_code, "createdAt": row.created_at}


def instant(value: datetime) -> datetime:
    # Older list callers send wall-clock times in UTC+8. The current page includes its offset.
    return value if value.tzinfo else value.replace(tzinfo=timezone(timedelta(hours=8)))


@router.get("/page", dependencies=[Depends(audit_reader)])
def page(db: Session = Depends(database), pageNo: Annotated[int, Query(ge=1, le=2147483647)] = 1,
         pageSize: Annotated[int, Query(ge=1, le=100)] = 20, userEmail: Annotated[str, Query(max_length=320)] = "",
         module: str = "", actionName: str = "", success: bool | None = None, resultCode: int | None = None,
         beginTime: datetime | None = None, endTime: datetime | None = None):
    """Read one stable page and its total from a single PostgreSQL snapshot."""
    end = instant(endTime) if endTime else datetime.now(timezone.utc)
    begin = instant(beginTime) if beginTime else end - timedelta(days=7)
    if end < begin or end - begin > timedelta(days=90):
        raise HTTPException(422, "查询时间范围须在 90 天以内")
    predicates = ["l.created_at BETWEEN :begin AND :end"]
    params = {"begin": begin, "end": end, "size": pageSize, "offset": (pageNo-1)*pageSize}
    if userEmail.strip():
        predicates.append(f"strpos(lower({ACTOR}),lower(:email)) > 0")
        params["email"] = userEmail.strip()
    if module and module not in ("system", "user"):
        predicates.append("false")
    if actionName:
        predicates.append("l.action=ANY(:actions)")
        params["actions"] = [code for code, label in ACTIONS.items() if actionName in label]
    if success is not None:
        predicates.append("(l.result_code=0)=:success")
        params["success"] = success
    if resultCode is not None:
        predicates.append("l.result_code=:result")
        params["result"] = resultCode
    rows = db.execute(text(f"""
        WITH filtered AS (SELECT {COLUMNS} {SOURCE} WHERE {" AND ".join(predicates)}),
        page AS (SELECT * FROM filtered ORDER BY created_at DESC,id DESC LIMIT :size OFFSET :offset)
        SELECT counts.total,page.* FROM (SELECT count(*) AS total FROM filtered) counts
        LEFT JOIN page ON true ORDER BY page.created_at DESC,page.id DESC
    """), params).all()
    return {"code": 0, "data": {"list": [event(row) for row in rows if row.id is not None],
                               "total": rows[0].total}, "msg": ""}


@router.get("/get", dependencies=[Depends(audit_reader)])
def detail(id: Annotated[int, Query(gt=0)], db: Session = Depends(database)):
    row = db.execute(text(f"SELECT {COLUMNS},l.changes {SOURCE} WHERE l.id=:id"), {"id": id}).one_or_none()
    if row is None:
        raise HTTPException(404, "日志不存在")
    return {"code": 0, "data": {**event(row), "changes": row.changes}, "msg": ""}
