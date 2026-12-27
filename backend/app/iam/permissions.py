from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from .sessions import authenticate


AUDIT_QUERY = "system:operate-log:query"
ROLE_QUERY = "system:role:query"


def granted_items(db: Session, roles, *, employee_id: int | None = None):
    """Read active grants for an employee or for a single role under inspection."""
    return db.execute(text("""
        WITH RECURSIVE membership AS (
            SELECT r.id,r.code FROM iam_role r WHERE r.enabled AND r.id=ANY(:role_ids)
              AND (CAST(:employee_id AS bigint) IS NULL OR EXISTS (
                  SELECT 1 FROM iam_user_role ur WHERE ur.role_id=r.id AND ur.user_id=:employee_id))
        ), active AS (
            SELECT m.* FROM iam_menu m WHERE m.parent_id IS NULL AND m.enabled
            UNION ALL
            SELECT m.* FROM iam_menu m JOIN active p ON m.parent_id=p.id WHERE m.enabled
        )
        SELECT a.*, (EXISTS (SELECT 1 FROM membership WHERE code='super_admin') OR EXISTS (
            SELECT 1 FROM iam_role_menu rm JOIN membership r ON r.id=rm.role_id WHERE rm.menu_id=a.id
        )) AS granted FROM active a
        WHERE a.permission IS NULL OR a.permission NOT IN (:audit_query,:role_query)
              OR EXISTS (SELECT 1 FROM membership WHERE code IN ('super_admin','manager'))
        ORDER BY a.sort,a.id
    """), {"role_ids": [role.id for role in roles], "employee_id": employee_id,
           "audit_query": AUDIT_QUERY, "role_query": ROLE_QUERY}).all()


def permission_info(db: Session, user):
    """Return enabled role grants and their visible ancestors in navigation order."""
    if user.must_change_password:
        raise HTTPException(403, "请先修改临时密码")
    roles = db.execute(text("""
        SELECT r.id,r.code FROM iam_user_role ur JOIN iam_role r ON r.id=ur.role_id
        WHERE ur.user_id=:uid AND r.enabled ORDER BY r.code
    """), {"uid": user.id}).all()
    codes = [role.code for role in roles]
    children = {}
    permissions = set()
    for item in granted_items(db, roles, employee_id=user.id):
        if item.granted and item.permission:
            permissions.add(item.permission)
        children.setdefault(item.parent_id, []).append(item)

    def menu_tree(parent_id):
        menu = []
        for item in children.get(parent_id, []):
            if not item.visible or item.kind == 3:
                continue
            nested = menu_tree(item.id)
            if nested or (item.kind == 2 and item.granted):
                menu.append({"id": item.id, "parentId": parent_id or 0, "name": item.name,
                             "path": item.path, "icon": item.icon, "children": nested})
        return menu

    return {"user": {"id": user.id, "email": user.email, "username": user.email,
                     "nickname": user.nickname, "deptId": user.dept_id},
            "roles": codes, "permissions": sorted(permissions), "menus": menu_tree(None),
            "isSuperAdmin": "super_admin" in codes, "mustChangePassword": False}


def has_permission(info, permission: str) -> bool:
    return info["isSuperAdmin"] or permission in info["permissions"]


def authorized_employee(request: Request, db: Session, permission: str):
    user = authenticate(db, request.headers.get("authorization", ""))
    info = permission_info(db, user)
    if not has_permission(info, permission):
        raise HTTPException(403, "无权执行此操作")
    return user, info


def employee_access(request: Request, db: Session, permission: str):
    user, _ = authorized_employee(request, db, permission)
    return user


def can_delete_business_record(actor, info, owner_id: int) -> bool:
    """Check ownership only after verifying the corresponding menu permission."""
    return actor.id == owner_id or info["isSuperAdmin"] or "manager" in info["roles"]


def can_delete_payment(actor, info, applicant_id: int, state: str) -> bool:
    if state == "paid":
        return info["isSuperAdmin"]
    return can_delete_business_record(actor, info, applicant_id)
