from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session


def permission_info(db: Session, user):
    """Return enabled role grants and their visible ancestors in navigation order."""
    if user.must_change_password:
        raise HTTPException(403, "请先修改临时密码")
    roles = db.scalars(text("""
        SELECT r.code FROM iam_user_role ur JOIN iam_role r ON r.id=ur.role_id
        WHERE ur.user_id=:uid AND r.enabled ORDER BY r.code
    """), {"uid": user.id}).all()
    super_admin = "super_admin" in roles
    rows = db.execute(text("""
        WITH RECURSIVE active AS (
            SELECT m.* FROM iam_menu m WHERE m.parent_id IS NULL AND m.enabled
            UNION ALL
            SELECT m.* FROM iam_menu m JOIN active p ON m.parent_id=p.id WHERE m.enabled
        )
        SELECT a.*, (:super_admin OR EXISTS (
            SELECT 1 FROM iam_role_menu rm
            JOIN iam_role r ON r.id=rm.role_id AND r.enabled
            JOIN iam_user_role ur ON ur.role_id=r.id
            WHERE ur.user_id=:uid AND rm.menu_id=a.id
        )) AS granted FROM active a ORDER BY a.sort, a.id
    """), {"uid": user.id, "super_admin": super_admin}).all()
    children = {}
    permissions = set()
    for item in rows:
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
            "roles": roles, "permissions": sorted(permissions), "menus": menu_tree(None),
            "isSuperAdmin": super_admin, "mustChangePassword": False}
