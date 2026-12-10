"""Read employee audit and payment history in one operation log."""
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
MODULE_NAMES = {"user": "用户管理", "payment": "付款管理"}
USER_SOURCE = """FROM iam_operation_log l LEFT JOIN iam_user a ON a.id=l.actor_id
                 LEFT JOIN iam_user t ON t.id=l.target_id"""
USER_COLUMNS = """'user' AS module_code,l.id,l.created_at,l.action,l.result_code,l.user_ip,
                  coalesce(l.actor_email,a.email,'员工 #' || l.actor_id) AS actor,
                  coalesce(l.actor_nickname,a.nickname) AS nickname,l.actor_nickname IS NULL AS legacy_nickname,
                  coalesce(l.target_email,t.email,'员工 #' || l.target_id) AS target"""
PAYMENT_SOURCE = """FROM finance_request_event e JOIN finance_request r ON r.id=e.request_id
                    JOIN iam_user a ON a.id=e.actor_id"""
PAYMENT_COLUMNS = """'payment' AS module_code,e.id,e.created_at,e.action,0 AS result_code,NULL::text AS user_ip,
                     a.email AS actor,a.nickname AS nickname,true AS legacy_nickname,r.application_no AS target"""
MODULE_QUERIES = {"user": f"SELECT {USER_COLUMNS} {USER_SOURCE} WHERE l.created_at BETWEEN :begin AND :end",
                  "payment": f"SELECT {PAYMENT_COLUMNS} {PAYMENT_SOURCE} WHERE e.created_at BETWEEN :begin AND :end"}


def audit_reader(request: Request, db: Session = Depends(database)):
    user = authenticate(db, request.headers.get("authorization", ""))
    if AUDIT_QUERY not in permission_info(db, user)["permissions"]:
        raise HTTPException(403, "仅超级管理员和管理员可以查看操作日志")


def event(row):
    action_name = ACTIONS.get(row.action, row.action) if row.module_code == "user" else row.action
    return {"id": row.id, "userEmail": row.actor, "userNickname": row.nickname,
            "nicknameFromProfile": row.legacy_nickname and row.nickname is not None, "target": row.target,
            "moduleCode": row.module_code, "module": MODULE_NAMES[row.module_code], "actionName": action_name, "userIp": row.user_ip,
            "resultCode": row.result_code, "createdAt": row.created_at}


def instant(value: datetime) -> datetime:
    # Older list callers send wall-clock times in UTC+8. The current page includes its offset.
    return value if value.tzinfo else value.replace(tzinfo=timezone(timedelta(hours=8)))


@router.get("/page", dependencies=[Depends(audit_reader)])
def page(db: Session = Depends(database), pageNo: Annotated[int, Query(ge=1, le=10000)] = 1,
         pageSize: Annotated[int, Query(ge=1, le=100)] = 20, userEmail: Annotated[str, Query(max_length=320)] = "",
         module: str = "", includePayment: bool = False, actionName: str = "", success: bool | None = None,
         resultCode: int | None = None,
         beginTime: datetime | None = None, endTime: datetime | None = None):
    """Read one stable page and its total from a single PostgreSQL snapshot."""
    end = instant(endTime) if endTime else datetime.now(timezone.utc)
    begin = instant(beginTime) if beginTime else end - timedelta(days=7)
    if end < begin or end - begin > timedelta(days=90):
        raise HTTPException(422, "查询时间范围须在 90 天以内")
    module = "user" if module == "system" else module
    if module and module not in MODULE_QUERIES:
        return {"code": 0, "data": {"list": [], "total": 0}, "msg": ""}
    # Old clients open details with just the ID, which is only unique within a module.
    source = (" UNION ALL ".join(MODULE_QUERIES.values()) if includePayment and not module
              else MODULE_QUERIES[module or "user"])
    predicates = []
    params = {"begin": begin, "end": end, "size": pageSize, "offset": (pageNo-1)*pageSize}
    if userEmail.strip():
        predicates.append("strpos(lower(actor),lower(:email)) > 0")
        params["email"] = userEmail.strip()
    if actionName:
        predicates.append("""((module_code='user' AND action=ANY(:user_actions))
            OR (module_code='payment' AND strpos(action,:action_name)>0))""")
        params["user_actions"] = [code for code, label in ACTIONS.items() if actionName in label]
        params["action_name"] = actionName
    if success is not None:
        predicates.append("(result_code=0)=:success")
        params["success"] = success
    if resultCode is not None:
        predicates.append("result_code=:result")
        params["result"] = resultCode
    where = " WHERE " + " AND ".join(predicates) if predicates else ""
    rows = db.execute(text(f"""
        WITH filtered AS (SELECT * FROM ({source}) AS events{where}),
        page AS (SELECT * FROM filtered ORDER BY created_at DESC,id DESC,module_code LIMIT :size OFFSET :offset)
        SELECT counts.total,page.* FROM (SELECT count(*) AS total FROM filtered) counts
        LEFT JOIN page ON true ORDER BY page.created_at DESC,page.id DESC,page.module_code
    """), params).all()
    return {"code": 0, "data": {"list": [event(row) for row in rows if row.id is not None],
                               "total": rows[0].total}, "msg": ""}


@router.get("/get", dependencies=[Depends(audit_reader)])
def detail(id: Annotated[int, Query(gt=0)], module: str = "user", db: Session = Depends(database)):
    if module == "payment":
        row = db.execute(text(f"""SELECT {PAYMENT_COLUMNS},p.name AS project_name {PAYMENT_SOURCE}
                                  JOIN finance_project p ON p.id=r.project_id WHERE e.id=:id"""), {"id": id}).one_or_none()
        if row is not None:
            return {"code": 0, "data": {**event(row), "projectName": row.project_name, "changes": None}, "msg": ""}
    elif module in ("", "user", "system"):
        row = db.execute(text(f"SELECT {USER_COLUMNS},l.changes {USER_SOURCE} WHERE l.id=:id"), {"id": id}).one_or_none()
        if row is not None:
            return {"code": 0, "data": {**event(row), "changes": row.changes}, "msg": ""}
    raise HTTPException(404, "日志不存在")
