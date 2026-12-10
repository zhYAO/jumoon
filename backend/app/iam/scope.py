"""Enabled employee role scopes, shared by queries and protected mutations."""
from sqlalchemy import text

# Keep the payment-specific role scope identical in queries and the role directory.
PAYMENT_SCOPE = "CASE WHEN r.code='super_admin' THEN 1 WHEN r.code='operator' THEN 5 ELSE r.data_scope END"


def has_all_payment_scope(db, uid) -> bool:
    return db.scalar(text(f"""SELECT EXISTS (
        SELECT 1 FROM iam_user_role ur JOIN iam_role r ON r.id=ur.role_id
        WHERE ur.user_id=:uid AND r.enabled AND ({PAYMENT_SCOPE})=1
    )"""), {"uid": uid})


def visible_employees(*, operator_is_personal=False, include_self=False):
    # 付款矩阵将运营限制为本人经办。先限制该岗位，再合并其他启用岗位的数据范围。
    scope = PAYMENT_SCOPE if operator_is_personal else "r.data_scope"
    own_row = "OR u.id=:uid" if include_self else ""
    return f"""
        WITH RECURSIVE viewer AS (
            SELECT u.id, u.dept_id, r.id AS role_id, r.code, {scope} AS data_scope
            FROM iam_user u JOIN iam_user_role ur ON ur.user_id=u.id
            JOIN iam_role r ON r.id=ur.role_id AND r.enabled WHERE u.id=:uid
        ), descendants(id) AS (
            SELECT dept_id FROM viewer WHERE data_scope=4 AND dept_id IS NOT NULL
            UNION
            SELECT d.id FROM iam_dept d JOIN descendants p ON d.parent_id=p.id
        ), visible_employee AS (
            SELECT u.* FROM iam_user u
            WHERE (EXISTS (SELECT 1 FROM viewer WHERE code='super_admin' OR data_scope=1)
                {own_row}
                OR (u.id=:uid AND EXISTS (SELECT 1 FROM viewer WHERE data_scope=5))
                OR u.dept_id IN (SELECT dept_id FROM viewer WHERE data_scope=3)
                OR u.dept_id IN (SELECT id FROM descendants)
                OR u.dept_id IN (SELECT rd.dept_id FROM iam_role_dept rd JOIN viewer v
                                 ON v.role_id=rd.role_id WHERE v.data_scope=2))
        )
"""
