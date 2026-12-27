"""Read employee, project and payment history in one operation log."""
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
MODULE_NAMES = {"user": "用户管理", "project": "项目管理", "membership": "项目管理", "payment": "付款管理"}
USER_SOURCE = """FROM iam_operation_log l LEFT JOIN iam_user a ON a.id=l.actor_id
                 LEFT JOIN iam_user t ON t.id=l.target_id"""
USER_COLUMNS = """'user' AS module_code,l.id,l.created_at,l.action,l.result_code,
                  coalesce(l.actor_email,a.email,'员工 #' || l.actor_id) AS actor,
                  coalesce(l.actor_nickname,a.nickname) AS nickname,l.actor_nickname IS NULL AS legacy_nickname,
                  coalesce(l.target_email,t.email,'员工 #' || l.target_id) AS target"""
PAYMENT_SOURCE = """FROM finance_request_event e JOIN finance_request r ON r.id=e.request_id
                    JOIN iam_user a ON a.id=e.actor_id"""
PAYMENT_COLUMNS = """'payment' AS module_code,e.id,e.created_at,e.action,0 AS result_code,
                     a.email AS actor,a.nickname AS nickname,true AS legacy_nickname,r.application_no AS target"""
# Creation requests persist the creator, time and idempotency key on the project.
# Legacy imports without a creation request cannot be attributed to a staff action.
PROJECT_QUERY = """SELECT 'project' AS module_code,p.id,p.created_at,'新建项目' AS action,0 AS result_code,
                          a.email AS actor,a.nickname AS nickname,true AS legacy_nickname,p.name AS target
                   FROM finance_project p JOIN iam_user a ON a.id=p.owner_id
                   WHERE p.creation_key IS NOT NULL AND p.created_at IS NOT NULL"""
# A project has one creation and at most one deletion. Preserve existing positive
# creation IDs and use the matching negative ID for the deletion detail.
PROJECT_DELETED = """SELECT 'project' AS module_code,-p.id AS id,p.deleted_at AS created_at,'删除项目' AS action,
                            0 AS result_code,a.email AS actor,a.nickname AS nickname,true AS legacy_nickname,p.name AS target
                     FROM finance_project p JOIN iam_user a ON a.id=p.deleted_by
                     WHERE p.deleted_at IS NOT NULL"""
# Membership IDs have their own namespace, independent of the project IDs above.
MEMBERSHIP_QUERY = """
    SELECT 'membership' AS module_code,change.id,change.created_at,change.action,0 AS result_code,
           a.email AS actor,a.nickname AS nickname,true AS legacy_nickname,
           p.name || ' · ' || c.name AS target
    FROM finance_project_creator pc
    JOIN finance_project p ON p.id=pc.project_id JOIN finance_creator c ON c.id=pc.creator_id
    CROSS JOIN LATERAL (VALUES (pc.id,pc.added_at,'添加达人',pc.added_by),
                               (-pc.id,pc.removed_at,'移出达人',pc.removed_by))
        AS change(id,created_at,action,actor_id)
    JOIN iam_user a ON a.id=change.actor_id"""
MODULE_QUERIES = {"project": " UNION ALL ".join((PROJECT_QUERY, PROJECT_DELETED, MEMBERSHIP_QUERY)),
                  "user": f"SELECT {USER_COLUMNS} {USER_SOURCE}",
                  "payment": f"SELECT {PAYMENT_COLUMNS} {PAYMENT_SOURCE}"}


def audit_reader(request: Request, db: Session = Depends(database)):
    user = authenticate(db, request.headers.get("authorization", ""))
    if AUDIT_QUERY not in permission_info(db, user)["permissions"]:
        raise HTTPException(403, "仅超级管理员和管理员可以查看操作日志")


def event(row):
    action_name = ACTIONS.get(row.action, row.action) if row.module_code == "user" else row.action
    return {"id": row.id, "userEmail": row.actor, "userNickname": row.nickname,
            "nicknameFromProfile": row.legacy_nickname and row.nickname is not None, "target": row.target,
            "moduleCode": row.module_code, "module": MODULE_NAMES[row.module_code], "actionName": action_name,
            "resultCode": row.result_code, "createdAt": row.created_at}


def instant(value: datetime) -> datetime:
    # Older list callers send wall-clock times in UTC+8. The current page includes its offset.
    return value if value.tzinfo else value.replace(tzinfo=timezone(timedelta(hours=8)))


@router.get("/page", dependencies=[Depends(audit_reader)])
def page(db: Session = Depends(database), pageNo: Annotated[int, Query(ge=1, le=2147483647)] = 1,
         pageSize: Annotated[int, Query(ge=1, le=100)] = 10, userEmail: Annotated[str, Query(max_length=320)] = "",
         actor: Annotated[str, Query(max_length=320)] = "",
         module: str = "", includePayment: bool = False, includeProject: bool = False,
         actionName: str = "", success: bool | None = None,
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
    sources = ["user"]
    if includePayment:
        sources.append("payment")
    if includeProject:
        sources.append("project")
    source = MODULE_QUERIES[module] if module else " UNION ALL ".join(MODULE_QUERIES[key] for key in sources)
    predicates = ["created_at BETWEEN :begin AND :end"]
    params = {"begin": begin, "end": end, "size": pageSize, "offset": (pageNo-1)*pageSize}
    if userEmail.strip():
        predicates.append("strpos(lower(actor),lower(:email)) > 0")
        params["email"] = userEmail.strip()
    if actor.strip():
        # Match the identity shown in each event, including saved nicknames before a rename.
        predicates.append("(strpos(lower(actor),lower(:keyword)) > 0 OR strpos(lower(nickname),lower(:keyword)) > 0)")
        params["keyword"] = actor.strip()
    if actionName:
        predicates.append("""((module_code='user' AND action=ANY(:user_actions))
            OR (module_code<>'user' AND strpos(action,:action_name)>0))""")
        params["user_actions"] = [code for code, label in ACTIONS.items() if actionName in label]
        params["action_name"] = actionName
    if success is not None:
        predicates.append("(result_code=0)=:success")
        params["success"] = success
    if resultCode is not None:
        predicates.append("result_code=:result")
        params["result"] = resultCode
    rows = db.execute(text(f"""
        WITH filtered AS (SELECT * FROM ({source}) AS events WHERE {" AND ".join(predicates)}),
        page AS (SELECT * FROM filtered ORDER BY created_at DESC,id DESC,module_code LIMIT :size OFFSET :offset)
        SELECT counts.total,page.* FROM (SELECT count(*) AS total FROM filtered) counts
        LEFT JOIN page ON true ORDER BY page.created_at DESC,page.id DESC,page.module_code
    """), params).all()
    return {"code": 0, "data": {"list": [event(row) for row in rows if row.id is not None],
                               "total": rows[0].total}, "msg": ""}


@router.get("/get", dependencies=[Depends(audit_reader)])
def detail(id: Annotated[int, Query(ge=-9223372036854775807, le=9223372036854775807)], module: str = "user", db: Session = Depends(database)):
    if id == 0 or (id < 0 and module not in ("project", "membership")):
        raise HTTPException(422, "日志编号无效")
    if module == "payment":
        row = db.execute(text(f"""SELECT {PAYMENT_COLUMNS},p.name AS project_name {PAYMENT_SOURCE}
                                  JOIN finance_project p ON p.id=r.project_id WHERE e.id=:id"""), {"id": id}).one_or_none()
        if row is not None:
            return {"code": 0, "data": {**event(row), "projectName": row.project_name, "changes": None}, "msg": ""}
    elif module == "membership":
        row = db.execute(text(MEMBERSHIP_QUERY + " WHERE pc.id=:link AND change.id=:id"),
                         {"link": abs(id), "id": id}).one_or_none()
        if row is not None:
            return {"code": 0, "data": {**event(row), "changes": f"{row.action}「{row.target}」。"}, "msg": ""}
    elif module == "project":
        query = PROJECT_QUERY if id > 0 else PROJECT_DELETED
        row = db.execute(text(query + " AND p.id=:id"), {"id": abs(id)}).one_or_none()
        if row is not None:
            return {"code": 0, "data": {**event(row), "changes": f"{row.action}「{row.target}」。"}, "msg": ""}
    elif module in ("", "user", "system"):
        row = db.execute(text(f"SELECT {USER_COLUMNS},l.changes {USER_SOURCE} WHERE l.id=:id"), {"id": id}).one_or_none()
        if row is not None:
            return {"code": 0, "data": {**event(row), "changes": row.changes}, "msg": ""}
    raise HTTPException(404, "日志不存在")
