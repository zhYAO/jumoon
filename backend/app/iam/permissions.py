from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from .sessions import digest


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


def authorized_employee(request: Request, db: Session, permission: str, *additional: str,
                        require_menu=False, denied="无权执行此操作"):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    user = db.execute(text("""
        WITH RECURSIVE employee AS (
            SELECT u.*, s.id AS session_id FROM iam_access a
            JOIN iam_session s ON s.id=a.session_id JOIN iam_user u ON u.id=s.user_id
            WHERE a.digest=:digest AND a.expires_at>now() AND s.expires_at>now()
              AND u.enabled AND u.deleted_at IS NULL
        ), membership AS (
            SELECT r.id,r.code FROM employee e JOIN iam_user_role ur ON ur.user_id=e.id
            JOIN iam_role r ON r.id=ur.role_id WHERE r.enabled
        ), active AS (
            SELECT id,permission FROM iam_menu WHERE parent_id IS NULL AND enabled
            UNION ALL
            SELECT m.id,m.permission FROM iam_menu m JOIN active p ON p.id=m.parent_id WHERE m.enabled
        )
        SELECT e.*, ARRAY(SELECT code FROM membership ORDER BY code) AS roles,
            ARRAY(SELECT DISTINCT a.permission FROM active a WHERE a.permission=ANY(:requested)
                AND (EXISTS (SELECT 1 FROM membership WHERE code='super_admin') OR EXISTS (
                    SELECT 1 FROM membership r JOIN iam_role_menu rm ON rm.role_id=r.id WHERE rm.menu_id=a.id))
                AND (a.permission NOT IN (:audit,:role) OR EXISTS (
                    SELECT 1 FROM membership WHERE code IN ('manager','super_admin')))) AS permissions
        FROM employee e
    """), {"digest": digest(token) if scheme.lower() == "bearer" and token else None,
           "requested": [permission, *additional], "audit": AUDIT_QUERY, "role": ROLE_QUERY}).one_or_none()
    if user is None:
        raise HTTPException(401, "登录已过期，请重新登录")
    if user.must_change_password:
        raise HTTPException(403, "请先修改临时密码")
    info = {"roles": user.roles, "permissions": user.permissions, "isSuperAdmin": "super_admin" in user.roles}
    if permission not in user.permissions and (require_menu or not info["isSuperAdmin"]):
        raise HTTPException(403, denied)
    return user, info


def employee_access(request: Request, db: Session, permission: str):
    user, _ = authorized_employee(request, db, permission)
    return user
