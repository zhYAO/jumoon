from datetime import datetime
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from .accounts import reset_password
from .permissions import permission_info
from .scope import visible_employees
from .auth import same_origin
from .sessions import authenticate, hasher

router = APIRouter(prefix="/admin-api/system")


class RoleOption(TypedDict):
    id: int
    code: str
    name: str


class EmployeeRow(TypedDict):
    id: int
    username: str
    email: str
    nickname: str
    passwordResetProtected: bool
    roleNames: list[str]
    status: int
    createdAt: datetime | None


class EmployeePage(TypedDict):
    list: list[EmployeeRow]
    total: int


class QueryResult[T](TypedDict):
    code: int
    data: T
    msg: str


def employee_access(request: Request, db: Session, permission: str):
    user = authenticate(db, request.headers.get("authorization", ""))
    info = permission_info(db, user)
    if not info["isSuperAdmin"] and permission not in info["permissions"]:
        raise HTTPException(403, "无权执行此操作")
    return user


def directory_reader(request: Request, db: Session = Depends(database)):
    return employee_access(request, db, "system:user:query")


def account_creator(request: Request, db: Session = Depends(database)):
    user = employee_access(request, db, "system:user:create")
    # The MVP form creates an employee without a department. Only an all-data
    # administrator can create and subsequently see that new record.
    allowed = db.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM iam_user_role ur JOIN iam_role r ON r.id=ur.role_id
            WHERE ur.user_id=:uid AND r.enabled AND (r.code='super_admin' OR r.data_scope=1))
    """), {"uid": user.id})
    if not allowed:
        raise HTTPException(403, "无权在当前数据范围内开通员工")
    return user


@router.get("/role/list-all-simple")
def role_options(request: Request, assignable: bool = False,
                 db: Session = Depends(database)) -> QueryResult[list[RoleOption]]:
    if assignable:
        account_creator(request, db)
    else:
        directory_reader(request, db)
    rows = db.execute(text("""
        SELECT id, code, coalesce(name, code) AS name FROM iam_role
        WHERE NOT :assignable OR (enabled AND code <> 'super_admin') ORDER BY id
    """), {"assignable": assignable}).mappings().all()
    return {"code": 0, "data": rows, "msg": ""}


class CreateEmployee(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True,
        min_length=3, max_length=320, pattern=r"^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$")]
    password: str = Field(min_length=6, max_length=1024, repr=False)
    nickname: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
    roleIds: list[Annotated[int, Field(gt=0, strict=True)]] = Field(min_length=1)
    status: Literal[0, 1]
    remark: str | None = Field(default=None, max_length=500)


@router.post("/user/create", dependencies=[Depends(same_origin)])
def create_employee(data: CreateEmployee, creator=Depends(account_creator),
                    db: Session = Depends(database)) -> QueryResult[int]:
    """Persist the account, all selected roles and audit event in one transaction."""
    role_ids = sorted(set(data.roleIds))
    if len(role_ids) != len(data.roleIds):
        raise HTTPException(422, "请勿重复选择同一角色")
    roles = db.execute(text("SELECT code, enabled FROM iam_role WHERE id=ANY(:ids) ORDER BY id FOR SHARE"),
                       {"ids": role_ids}).all()
    if len(roles) != len(role_ids) or any(not role.enabled for role in roles):
        raise HTTPException(400, "所选角色不存在或已停用")
    if any(role.code == "super_admin" for role in roles):
        raise HTTPException(403, "超级管理员只能通过初始化命令开通")
    uid = db.scalar(text("""
        INSERT INTO iam_user(email,nickname,password_hash,enabled,remark)
        VALUES (:email,:nickname,:hash,:enabled,:remark)
        ON CONFLICT (email) DO NOTHING RETURNING id
    """), {"email": data.email, "nickname": data.nickname, "hash": hasher.hash(data.password),
           "enabled": data.status == 0, "remark": data.remark})
    if uid is None:
        raise HTTPException(409, "工作邮箱已存在")
    db.execute(text("INSERT INTO iam_user_role(user_id,role_id) VALUES (:uid,:rid)"),
               [{"uid": uid, "rid": role_id} for role_id in role_ids])
    db.execute(text("""
        INSERT INTO iam_operation_log(actor_id,target_id,action) VALUES (:actor,:target,'system:user:create')
    """), {"actor": creator.id, "target": uid})
    db.commit()
    return {"code": 0, "data": uid, "msg": ""}


@router.get("/user/page")
def employee_page(user=Depends(directory_reader), db: Session = Depends(database),
                  pageNo: Annotated[int, Query(ge=1, le=2147483647)] = 1,
                  pageSize: Annotated[int, Query(ge=1, le=100)] = 20,
                  email: Annotated[str, Query(max_length=320)] = "",
                  nickname: Annotated[str, Query(max_length=128)] = "",
                  roleId: Annotated[int | None, Query(gt=0)] = None,
                  deptId: Annotated[int | None, Query(gt=0)] = None,
                  status: Annotated[int | None, Query(ge=0, le=1)] = None) -> QueryResult[EmployeePage]:
    """Count and paginate the same visible rows before loading the page's role labels."""
    predicates = []
    params = {"uid": user.id, "size": pageSize, "offset": (pageNo - 1) * pageSize}
    if email.strip():
        predicates.append("strpos(lower(u.email), lower(:email)) > 0")
        params["email"] = email.strip()
    if nickname.strip():
        predicates.append("strpos(lower(u.nickname), lower(:nickname)) > 0")
        params["nickname"] = nickname.strip()
    if deptId is not None:
        predicates.append("u.dept_id = :dept")
        params["dept"] = deptId
    if status is not None:
        predicates.append("u.enabled = :enabled")
        params["enabled"] = status == 0
    if roleId is not None:
        predicates.append("EXISTS (SELECT 1 FROM iam_user_role ur WHERE ur.user_id=u.id AND ur.role_id=:role)")
        params["role"] = roleId
    filters = "".join(" AND " + predicate for predicate in predicates)
    # UNION deduplicates departments even if legacy department data contains a cycle.
    rows = db.execute(text(visible_employees() + """, filtered AS (
            SELECT u.* FROM visible_employee u WHERE true
        """ + filters + """
        ), page AS (
            SELECT * FROM filtered ORDER BY id LIMIT :size OFFSET :offset
        )
        SELECT counts.total, (p.id=:uid OR EXISTS (SELECT 1 FROM iam_user_role ur JOIN iam_role r ON r.id=ur.role_id
               WHERE ur.user_id=p.id AND r.code='super_admin')) AS protected, p.id, p.email, p.nickname, p.enabled, p.created_at,
               ARRAY(SELECT coalesce(r.name,r.code) FROM iam_user_role ur
                     JOIN iam_role r ON r.id=ur.role_id WHERE ur.user_id=p.id ORDER BY r.id) AS roles
        FROM (SELECT count(*) AS total FROM filtered) counts
        LEFT JOIN page p ON true ORDER BY p.id
    """), params).all()
    records = [{"id": row.id, "username": row.email, "email": row.email, "nickname": row.nickname,
                "passwordResetProtected": row.protected, "roleNames": row.roles, "status": 0 if row.enabled else 1,
                "createdAt": row.created_at} for row in rows if row.id is not None]
    return {"code": 0, "data": {"list": records, "total": rows[0].total}, "msg": ""}

class PasswordReset(BaseModel):
    id: int = Field(gt=0)
    password: str = Field(min_length=6, max_length=1024)


@router.put("/user/update-password")
def update_password(data: PasswordReset, request: Request, db: Session = Depends(database)):
    same_origin(request)
    user = employee_access(request, db, "system:user:update-password")
    if user.id == data.id:
        raise HTTPException(403, "无法在此重置自己的密码")
    target = db.scalar(text(visible_employees() + """
        SELECT u.id FROM iam_user u JOIN visible_employee v ON v.id=u.id
        WHERE u.id=:target FOR UPDATE OF u
    """), {"uid": user.id, "target": data.id})
    if target is None:
        raise HTTPException(404, "员工不存在或不在可见范围内")
    if db.scalar(text("""SELECT EXISTS (SELECT 1 FROM iam_user_role ur JOIN iam_role r
                         ON r.id=ur.role_id WHERE ur.user_id=:id AND r.code='super_admin')"""), {"id": target}):
        raise HTTPException(403, "无法在此重置超级管理员密码")
    reset_password(db, target, data.password)
    db.commit()
    return {"code": 0, "data": True, "msg": ""}
