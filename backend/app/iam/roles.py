"""Read role settings and the grants effective for that role alone."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from .permissions import ROLE_QUERY, granted_items, permission_info
from .scope import PAYMENT_SCOPE
from .sessions import authenticate

router = APIRouter(prefix="/admin-api/system/role")
COLUMNS = "id,coalesce(name,code) AS name,code,builtin,sort,enabled,data_scope,remark"


def directory_reader(request: Request, db: Session = Depends(database)):
    actor = authenticate(db, request.headers.get("authorization", ""))
    if ROLE_QUERY not in permission_info(db, actor)["permissions"]:
        raise HTTPException(403, "无权查看角色管理")


def role_summary(row):
    return {"id": row.id, "name": row.name, "code": row.code, "type": 1 if row.builtin else 2,
            "sort": row.sort, "status": 0 if row.enabled else 1, "remark": row.remark,
            "dataScope": 1 if row.code == "super_admin" else row.data_scope}


@router.get("/page", dependencies=[Depends(directory_reader)])
def page(db: Session = Depends(database), pageNo: Annotated[int, Query(ge=1, le=2147483647)] = 1,
         pageSize: Annotated[int, Query(ge=1, le=100)] = 20, name: Annotated[str, Query(max_length=128)] = "",
         code: Annotated[str, Query(max_length=128)] = "", status: Annotated[int | None, Query(ge=0, le=1)] = None,
         role_type: Annotated[int | None, Query(alias="type", ge=1, le=2)] = None):
    """Filter and paginate the same snapshot, including an empty result page."""
    rows = db.execute(text(f"""
        WITH filtered AS (SELECT {COLUMNS} FROM iam_role
          WHERE strpos(lower(coalesce(name,code)),lower(:name))>0 AND strpos(lower(code),lower(:code))>0
            AND (:any_status OR enabled=:enabled) AND (:any_type OR builtin=:builtin)),
        page AS (SELECT * FROM filtered ORDER BY sort,id LIMIT :size OFFSET :offset)
        SELECT counts.total,p.* FROM (SELECT count(*) AS total FROM filtered) counts LEFT JOIN page p ON true
        ORDER BY p.sort,p.id
    """), {"name": name.strip(), "code": code.strip(), "any_status": status is None, "enabled": status == 0,
           "any_type": role_type is None, "builtin": role_type == 1, "size": pageSize,
           "offset": (pageNo-1)*pageSize}).all()
    return {"code": 0, "data": {"list": [role_summary(row) for row in rows if row.id is not None],
                               "total": rows[0].total}, "msg": ""}


@router.get("/get", dependencies=[Depends(directory_reader)])
def detail(id: Annotated[int, Query(gt=0)], db: Session = Depends(database)):
    row = db.execute(text(f"SELECT {COLUMNS},{PAYMENT_SCOPE} AS payment_scope FROM iam_role r WHERE id=:id"), {"id": id}).one_or_none()
    if row is None:
        raise HTTPException(404, "角色不存在")
    items = granted_items(db, [row]) if row.enabled else []
    grants = [{"name": m.name, "permission": m.permission} for m in items if m.granted and m.permission]
    payment_scope = row.payment_scope if any(g["permission"] == "finance:paid:query" for g in grants) else None
    departments = []
    if row.data_scope == 2 and row.code != "super_admin":
        departments = db.scalars(text("""SELECT d.name FROM iam_role_dept rd JOIN iam_dept d ON d.id=rd.dept_id
                                         WHERE rd.role_id=:id ORDER BY d.name,d.id"""), {"id": id}).all()
    return {"code": 0, "data": {**role_summary(row), "grants": grants, "departments": departments,
                              "paymentScope": payment_scope}, "msg": ""}
