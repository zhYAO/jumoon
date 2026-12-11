from uuid import uuid4

import pytest
from sqlalchemy import text

BASE = "/admin-api/system"
PAGE = BASE + "/user/page"
OPTIONS = BASE + "/role/list-all-simple"


def sign_in(client, credentials):
    result = client.post(BASE + "/auth/login", json=credentials)
    return {"Authorization": "Bearer " + result.json()["data"]["accessToken"]}


def bind(db, uid, code):
    db.execute(text("""
        INSERT INTO iam_user_role(user_id,role_id)
        SELECT :uid,id FROM iam_role WHERE code=:code
        ON CONFLICT (user_id,role_id) DO NOTHING
    """), {"uid": uid, "code": code})


def test_access_required(employee):
    client, db, uid, credentials = employee
    auth = sign_in(client, credentials)
    for path in (PAGE, OPTIONS):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=auth).status_code == 403
    bind(db, uid, "manager")
    db.execute(text("UPDATE iam_user SET must_change_password=true WHERE id=:uid"), {"uid": uid})
    assert client.get(PAGE, headers=auth).status_code == 403


@pytest.mark.parametrize("code", ["manager", "super_admin"])
def test_admin_directory(employee, code):
    client, db, uid, credentials = employee
    bind(db, uid, code)
    auth = sign_in(client, credentials)
    marker = uuid4().hex
    for enabled in (True, False, False):
        target = db.scalar(text("""INSERT INTO iam_user(email,nickname,password_hash,enabled)
            VALUES (:email,:name,'fixture',:enabled) RETURNING id"""), {
            "email": uuid4().hex + "@example.test", "name": marker, "enabled": enabled})
        bind(db, target, "bd")
    def page(**params):
        result = client.get(PAGE, params=params, headers=auth)
        assert result.status_code == 200, result.text
        return result.json()["data"]

    assert page(nickname=marker)["total"] == 3
    first = page(nickname=marker, status=1, pageSize=1)
    second = page(nickname=marker, status=1, pageSize=1, pageNo=2)
    assert first["total"] == second["total"] == 2
    assert first["list"][0]["id"] < second["list"][0]["id"]
    assert page(nickname=marker, status=1, pageNo=3, pageSize=1) == {"list": [], "total": 2}
    rid = db.scalar(text("SELECT id FROM iam_role WHERE code=:code"), {"code": code})
    row, = page(email=credentials["email"].upper(), roleId=rid, status=0)["list"]
    assert set(row) == {"id", "username", "email", "nickname", "createdAt", "status", "roleIds", "roleNames", "canEditProfile", "remark", "managementProtected", "passwordResetProtected"}
    assert row["passwordResetProtected"] is True
    assert row["id"] == uid and row["createdAt"]
    assert page(nickname=marker, roleId=rid) == {"list": [], "total": 0}
    assert client.get(PAGE, params={"pageSize": 101}, headers=auth).status_code == 422
    assert client.get(OPTIONS, headers=auth).status_code == 200


def test_employee_role_scope_precedes_pagination(employee):
    client, db, uid, credentials = employee
    marker = uuid4().hex
    def department(parent=None):
        return db.scalar(text("INSERT INTO iam_dept(name,parent_id) VALUES ('部门',:p) RETURNING id"), {"p": parent})
    root = department()
    child = department(root)
    other = department()
    db.execute(text("UPDATE iam_user SET dept_id=:root,nickname=:name WHERE id=:uid"),
               {"root": root, "name": marker, "uid": uid})
    for dept in [root, child, other, None]:
        target = db.scalar(text("""INSERT INTO iam_user(email,nickname,password_hash,dept_id)
            VALUES (:email,:name,'fixture',:dept) RETURNING id"""), {
            "email": uuid4().hex + "@example.test", "name": marker, "dept": dept})
        bind(db, target, "bd")
    rid = db.scalar(text("INSERT INTO iam_role(code,data_scope) VALUES (:c,5) RETURNING id"), {"c": uuid4().hex})
    db.execute(text("UPDATE iam_user_role SET role_id=:rid WHERE user_id=:uid"), {"uid": uid, "rid": rid})
    db.execute(text("""INSERT INTO iam_role_menu SELECT :rid,id FROM iam_menu
                       WHERE permission='system:user:query'"""), {"rid": rid})
    auth = sign_in(client, credentials)
    def count():
        page = client.get(PAGE, params={"nickname": marker, "pageSize": 1}, headers=auth)
        assert page.status_code == 200
        return page.json()["data"]["total"]

    assert count() == 1
    for scope, expected in [(3, 2), (4, 3), (1, 5)]:
        db.execute(text("UPDATE iam_role SET data_scope=:s WHERE id=:rid"), {"s": scope, "rid": rid})
        assert count() == expected
    db.execute(text("UPDATE iam_role SET data_scope=2 WHERE id=:rid"), {"rid": rid})
    db.execute(text("INSERT INTO iam_role_dept VALUES (:rid,:dept)"), {"rid": rid, "dept": other})
    assert count() == 1
    # The second enabled role contributes the viewer in addition to the named department.
    second = db.scalar(text("INSERT INTO iam_role(code,data_scope) VALUES (:c,5) RETURNING id"), {"c": uuid4().hex})
    db.execute(text("INSERT INTO iam_user_role VALUES (:uid,:rid)"), {"uid": uid, "rid": second})
    assert count() == 2
    db.execute(text("UPDATE iam_role SET data_scope=1 WHERE id=:rid"), {"rid": second})
    assert count() == 5
    db.execute(text("UPDATE iam_role SET enabled=false WHERE id=:rid"), {"rid": second})
    assert count() == 1
    db.execute(text("UPDATE iam_role SET enabled=false WHERE id=:rid"), {"rid": rid})
    assert client.get(PAGE, headers=auth).status_code == 403
