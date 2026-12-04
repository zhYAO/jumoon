from datetime import datetime
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from .accounts import reset_password, set_employee_enabled
from .audit import record_employee_event, role_change_text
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
    canEditProfile: bool
    remark: str | None
    managementProtected: bool
    passwordResetProtected: bool
    roleIds: list[int]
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


def authorized_employee(request: Request, db: Session, permission: str):
    user = authenticate(db, request.headers.get("authorization", ""))
    info = permission_info(db, user)
    if not info["isSuperAdmin"] and permission not in info["permissions"]:
        raise HTTPException(403, "无权执行此操作")
    return user, info


def employee_access(request: Request, db: Session, permission: str):
    user, _ = authorized_employee(request, db, permission)
    return user


def directory_reader(request: Request, db: Session = Depends(database)):
    return authorized_employee(request, db, "system:user:query")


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
def role_options(request: Request, assignable: bool = False, purpose: Literal["create", "edit"] = "create",
                 db: Session = Depends(database)) -> QueryResult[list[RoleOption]]:
    if assignable and purpose == "edit":
        employee_access(request, db, "system:user:update")
    elif assignable:
        account_creator(request, db)
    else:
        directory_reader(request, db)
    rows = db.execute(text("""
        SELECT id, code, coalesce(name, code) AS name FROM iam_role
        WHERE NOT :assignable OR (enabled AND code <> 'super_admin') ORDER BY id
    """), {"assignable": assignable}).mappings().all()
    return {"code": 0, "data": rows, "msg": ""}


Nickname = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Remark = Annotated[str, Field(max_length=500)]


RoleIds = Annotated[list[Annotated[int, Field(gt=0, strict=True)]], Field(min_length=1)]


def assignable_role_ids(db: Session, selected: list[int]) -> list[int]:
    role_ids = sorted(set(selected))
    if len(role_ids) != len(selected):
        raise HTTPException(422, "请勿重复选择同一角色")
    roles = db.execute(text("SELECT code, enabled FROM iam_role WHERE id=ANY(:ids) ORDER BY id FOR SHARE"),
                       {"ids": role_ids}).all()
    if len(roles) != len(role_ids) or any(not role.enabled for role in roles):
        raise HTTPException(400, "所选角色不存在或已停用")
    if any(role.code == "super_admin" for role in roles):
        raise HTTPException(403, "超级管理员只能通过初始化命令开通")
    return role_ids


class CreateEmployee(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True,
        min_length=3, max_length=320, pattern=r"^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$")]
    password: str = Field(min_length=6, max_length=1024, repr=False)
    nickname: Nickname
    roleIds: RoleIds
    status: Literal[0, 1]
    remark: Remark | None = None


@router.post("/user/create", dependencies=[Depends(same_origin)])
def create_employee(data: CreateEmployee, request: Request, creator=Depends(account_creator),
                    db: Session = Depends(database)) -> QueryResult[int]:
    """Persist the account, all selected roles and audit event in one transaction."""
    role_ids = assignable_role_ids(db, data.roleIds)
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
    record_employee_event(db, request, creator, uid, "system:user:create", "开通员工账号。")
    db.commit()
    return {"code": 0, "data": uid, "msg": ""}


@router.get("/user/page")
def employee_page(reader=Depends(directory_reader), db: Session = Depends(database),
                  pageNo: Annotated[int, Query(ge=1, le=2147483647)] = 1,
                  pageSize: Annotated[int, Query(ge=1, le=100)] = 20,
                  email: Annotated[str, Query(max_length=320)] = "",
                  nickname: Annotated[str, Query(max_length=128)] = "",
                  roleId: Annotated[int | None, Query(gt=0)] = None,
                  deptId: Annotated[int | None, Query(gt=0)] = None,
                  status: Annotated[int | None, Query(ge=0, le=1)] = None) -> QueryResult[EmployeePage]:
    """Count and paginate the same visible rows before loading the page's role labels."""
    user, info = reader
    editor = info["isSuperAdmin"] or "system:user:update" in info["permissions"]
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
    rows = db.execute(text(visible_employees(include_self=editor) + """, filtered AS (
            SELECT u.* FROM visible_employee u WHERE u.deleted_at IS NULL
        """ + filters + """
        ), page AS (
            SELECT * FROM filtered ORDER BY id LIMIT :size OFFSET :offset
        )
        SELECT counts.total, (p.id=:uid OR EXISTS (SELECT 1 FROM iam_user_role ur JOIN iam_role r ON r.id=ur.role_id
               WHERE ur.user_id=p.id AND r.code='super_admin')) AS protected, p.id, p.email, p.nickname, p.remark, p.enabled, p.created_at,
               ARRAY(SELECT ur.role_id FROM iam_user_role ur WHERE ur.user_id=p.id ORDER BY ur.role_id) AS role_ids,
               ARRAY(SELECT coalesce(r.name,r.code) FROM iam_user_role ur
                     JOIN iam_role r ON r.id=ur.role_id WHERE ur.user_id=p.id ORDER BY r.id) AS roles
        FROM (SELECT count(*) AS total FROM filtered) counts
        LEFT JOIN page p ON true ORDER BY p.id
    """), params).all()
    records = []
    for row in rows:
        if row.id is None:
            continue
        can_edit = editor and (row.id == user.id or not row.protected)
        records.append({"id": row.id, "username": row.email, "email": row.email, "nickname": row.nickname,
                        "canEditProfile": can_edit, "remark": row.remark if can_edit else None,
                        "managementProtected": row.protected, "passwordResetProtected": row.protected,
                        "roleIds": row.role_ids, "roleNames": row.roles, "status": 0 if row.enabled else 1, "createdAt": row.created_at})
    return {"code": 0, "data": {"list": records, "total": rows[0].total}, "msg": ""}

class PasswordReset(BaseModel):
    id: int = Field(gt=0)
    password: str = Field(min_length=6, max_length=1024)


def lock_managed_employee(db: Session, actor_id: int, target_id: int, *, allow_self: bool = False) -> int:
    """Only profile edits may target the acting employee, including the sole super admin."""
    if actor_id == target_id and not allow_self:
        raise HTTPException(403, "无法在此操作自己的账号")
    target = db.scalar(text(visible_employees(include_self=allow_self) + """
        SELECT u.id FROM iam_user u JOIN visible_employee v ON v.id=u.id
        WHERE u.id=:target AND u.deleted_at IS NULL FOR UPDATE OF u
    """), {"uid": actor_id, "target": target_id})
    if target is None:
        raise HTTPException(404, "员工不存在或不在可见范围内")
    if target != actor_id and db.scalar(text("""SELECT EXISTS (SELECT 1 FROM iam_user_role ur JOIN iam_role r
                         ON r.id=ur.role_id WHERE ur.user_id=:id AND r.code='super_admin')"""), {"id": target}):
        raise HTTPException(403, "无法在此操作超级管理员账号")
    return target


@router.put("/user/update-password")
def update_password(data: PasswordReset, request: Request, db: Session = Depends(database)):
    same_origin(request)
    user = employee_access(request, db, "system:user:update-password")
    target = lock_managed_employee(db, user.id, data.id)
    reset_password(db, target, data.password)
    record_employee_event(db, request, user, target, "system:user:update-password", "重置密码并撤销已有会话。")
    db.commit()
    return {"code": 0, "data": True, "msg": ""}


class EmployeeStatus(BaseModel):
    id: int = Field(gt=0)
    status: int = Field(strict=True, ge=0, le=1)


@router.put("/user/update-status")
def update_status(data: EmployeeStatus, request: Request, db: Session = Depends(database)):
    """Apply an authorized status change under the same lock as login."""
    same_origin(request)
    user = employee_access(request, db, "system:user:update")
    target = lock_managed_employee(db, user.id, data.id)
    set_employee_enabled(db, target, enabled=data.status == 0)
    record_employee_event(db, request, user, target, "system:user:update-status", "设置为启用。" if data.status == 0 else "设置为停用。")
    db.commit()
    return {"code": 0, "data": True, "msg": ""}


class EmployeeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(gt=0)
    roleIds: RoleIds | None = None
    originalRoleIds: RoleIds | None = None
    nickname: Nickname | None = None
    remark: Remark | None = None
    status: int | None = Field(default=None, strict=True, ge=0, le=1)


@router.put("/user/update", dependencies=[Depends(same_origin)])
def update_employee(data: EmployeeUpdate, request: Request, db: Session = Depends(database)) -> QueryResult[bool]:
    """Apply the submitted changes together under the target employee lock."""
    actor = employee_access(request, db, "system:user:update")
    fields = data.model_fields_set - {"id"}
    if not fields or ("nickname" in fields and data.nickname is None) or ("status" in fields and data.status is None):
        raise HTTPException(422, "请选择有效的修改项")
    if ("roleIds" in fields and data.roleIds is None) or ("originalRoleIds" in fields and data.roleIds is None):
        raise HTTPException(422, "请选择至少一个角色")
    target = lock_managed_employee(db, actor.id, data.id, allow_self=not fields.intersection({"status", "roleIds"}))
    changes = []
    action = "system:user:update"
    if data.roleIds is not None:
        selected = set(assignable_role_ids(db, data.roleIds))
        current = set(db.scalars(text("SELECT role_id FROM iam_user_role WHERE user_id=:id"), {"id": target}))
        # A retry of the same save is safe, but a stale form must not undo a colleague's changes.
        if current != selected and data.originalRoleIds is not None and current != set(data.originalRoleIds):
            # The stale form was rejected before any employee mutation.
            record_employee_event(db, request, actor, target, "system:user:assign-role", "角色已由其他人修改，本次未保存。", 409)
            db.commit()
            raise HTTPException(409, "角色已由其他人修改，请刷新列表后重试")
        if selected != current:
            action = "system:user:assign-role"
            changes.append(role_change_text(db, current, selected))
        removed = current - selected
        if removed:
            db.execute(text("DELETE FROM iam_user_role WHERE user_id=:id AND role_id=ANY(:roles)"),
                       {"id": target, "roles": sorted(removed)})
        added = selected - current
        if added:
            db.execute(text("INSERT INTO iam_user_role(user_id,role_id) VALUES (:id,:role)"),
                       [{"id": target, "role": role} for role in sorted(added)])
    if fields & {"nickname", "remark"}:
        changes.append("保存" + "、".join(label for key, label in [("nickname", "昵称"), ("remark", "备注")] if key in fields) + "。")
        db.execute(text("""
            UPDATE iam_user SET nickname=coalesce(:nickname, nickname),
                remark=CASE WHEN :write_remark THEN :remark ELSE remark END WHERE id=:id
        """), {"id": target, "nickname": data.nickname, "remark": data.remark or None, "write_remark": "remark" in fields})
    if data.status is not None:
        set_employee_enabled(db, target, enabled=data.status == 0)
        changes.append("设置为启用。" if data.status == 0 else "设置为停用。")
    if changes:
        record_employee_event(db, request, actor, target, action, "".join(changes))
    db.commit()
    return {"code": 0, "data": True, "msg": ""}


@router.delete("/user/delete", dependencies=[Depends(same_origin)])
def delete_employee(id: Annotated[int, Query(gt=0)], request: Request, db: Session = Depends(database)) -> QueryResult[bool]:
    actor = employee_access(request, db, "system:user:delete")
    target = lock_managed_employee(db, actor.id, id)
    set_employee_enabled(db, target, enabled=False)
    db.execute(text("UPDATE iam_user SET deleted_at=now() WHERE id=:id"), {"id": target})
    record_employee_event(db, request, actor, target, "system:user:delete", "删除账号并撤销全部会话，保留历史业务归属。")
    db.commit()
    return {"code": 0, "data": True, "msg": ""}
