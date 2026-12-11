from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.iam.sessions import COOKIE_PATH, hasher

BASE = "/admin-api/system"
CREATE = BASE + "/user/create"
OPTIONS = BASE + "/role/list-all-simple"


def creator(employee, role):
    client, db, uid, credentials = employee
    db.execute(text("""UPDATE iam_user_role SET role_id=(SELECT id FROM iam_role WHERE code=:role)
                       WHERE user_id=:uid"""), {"uid": uid, "role": role})
    token = client.post(COOKIE_PATH + "/login", json=credentials).json()["data"]["accessToken"]
    return client, db, {"Authorization": "Bearer " + token}


def payload(**changes):
    return {"email": uuid4().hex + "@example.test", "nickname": "新员工",
            "password": uuid4().hex, "status": 0, **changes}


@pytest.mark.parametrize("actor", ["manager", "super_admin"])
def test_create_multiple_administrators_and_authenticate(employee, actor):
    client, db, headers = creator(employee, actor)
    options = client.get(OPTIONS, params={"assignable": True}, headers=headers).json()["data"]
    assert "super_admin" not in {r["code"] for r in options}
    manager_id = next(r["id"] for r in options if r["code"] == "manager")
    for _ in range(2):
        body = payload(roleIds=[manager_id], remark="内部备注")
        response = client.post(CREATE, json=body, headers=headers)
        assert response.status_code == 200, response.text
        record = db.execute(text("""SELECT u.*,ur.role_id FROM iam_user u
            JOIN iam_user_role ur ON ur.user_id=u.id WHERE u.id=:uid"""),
            {"uid": response.json()["data"]}).one()
        assert record.role_id == manager_id and record.remark == "内部备注" and record.must_change_password
        assert hasher.verify(record.password_hash, body["password"])
        assert db.scalar(text("SELECT count(*) FROM iam_operation_log WHERE target_id=:uid AND actor_id=:actor"),
                         {"uid": record.id, "actor": employee[2]}) == 1
        login = client.post(COOKIE_PATH + "/login", json={"email": body["email"], "password": body["password"]})
        assert login.json()["data"]["mustChangePassword"]


def test_single_role_conflict_and_reserved_role(employee):
    client, db, headers = creator(employee, "manager")
    role_id = db.scalar(text("SELECT id FROM iam_role WHERE code='super_admin'"))
    body = payload()
    assert client.post(CREATE, json=body, headers=headers).status_code == 422
    for roles, expected in [([], 422), ([role_id], 403), ([role_id, role_id], 422), ([987654321], 400)]:
        assert client.post(CREATE, json={**body, "roleIds": roles}, headers=headers).status_code == expected
    body["roleIds"] = [db.scalar(text("SELECT id FROM iam_role WHERE code='bd'"))]
    assert client.post(CREATE, json={**body, "email":"bad"}, headers=headers).status_code == 422
    assert client.post(CREATE, json={**body, "password":"short"}, headers=headers).status_code == 422
    assert not db.scalar(text("SELECT id FROM iam_user WHERE email=:email"), {"email": body["email"]})
    uid = client.post(CREATE, json={**body,"status":1}, headers=headers).json()["data"]
    assert uid
    assert client.post(CREATE, json={**body, "email":body["email"].upper()}, headers=headers).status_code == 409
    assert db.scalar(text("SELECT count(*) FROM iam_operation_log WHERE target_id=:uid"), {"uid": uid}) == 1
    assert client.post(COOKIE_PATH + "/login", json={"email":body["email"],"password":body["password"]}).status_code == 403


def test_creation_authority_and_source(employee):
    client, db, headers = creator(employee, "bd")
    role_id = db.scalar(text("SELECT id FROM iam_role WHERE code='bd'"))
    body = payload(roleIds=[role_id])
    assert client.post(CREATE, json=body).status_code == 401
    assert client.post(CREATE, json=body, headers=headers).status_code == 403
    assert client.get(OPTIONS, params={"assignable": True}, headers=headers).status_code == 403
    db.execute(text("UPDATE iam_user_role SET role_id=(SELECT id FROM iam_role WHERE code='manager') WHERE user_id=:uid"), {"uid":employee[2]})
    assert client.post(CREATE, json=body, headers={**headers, "Origin":"https://other.test"}).status_code == 403
    db.execute(text("UPDATE iam_role SET data_scope=3 WHERE code='manager'"))
    assert client.post(CREATE, json=body, headers=headers).status_code == 403


def test_database_enforces_unique_super_and_unique_grant(employee):
    _, db, uid, _ = employee
    second = db.scalar(text("""INSERT INTO iam_user(email,nickname,password_hash)
                            VALUES (:e,'second','fixture') RETURNING id"""), {"e":uuid4().hex + "@example.test"})
    def bind(target, code):
        db.execute(text("INSERT INTO iam_user_role SELECT :u,id FROM iam_role WHERE code=:r"), {"u":target,"r":code})
    db.execute(text("""UPDATE iam_user_role SET role_id=(SELECT id FROM iam_role WHERE code='super_admin')
                       WHERE user_id=:uid"""), {"uid": uid})
    bind(uid,"manager")
    for target, code in [(second,"super_admin"),(uid,"manager")]:
        with pytest.raises(IntegrityError), db.begin_nested():
            bind(target,code)


def test_database_requires_role_on_insert_and_unassignment(employee):
    _, db, uid, _ = employee
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text("""INSERT INTO iam_user(email,nickname,password_hash)
                           VALUES (:email,'员工','fixture')"""), {"email": uuid4().hex + "@example.test"})
        db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text("DELETE FROM iam_user_role WHERE user_id=:uid"), {"uid": uid})
        db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def test_multiple_roles_all_or_nothing_and_directory_filters(employee):
    client, db, headers = creator(employee, "manager")
    ids = dict(db.execute(text("SELECT code, id FROM iam_role")).all())
    roles = [ids["bd"], ids["manager"]]
    body = payload(roleIds=roles)
    db.execute(text("UPDATE iam_role SET enabled=false WHERE code='finance'"))
    for invalid, status in [(ids["super_admin"], 403), (ids["finance"], 400), (987654321, 400)]:
        assert client.post(CREATE, json={**body, "roleIds": [roles[0], invalid]}, headers=headers).status_code == status
        assert not db.scalar(text("SELECT id FROM iam_user WHERE email=:email"), {"email": body["email"]})
    result = client.post(CREATE, json=body, headers=headers)
    assert result.status_code == 200
    for role in roles:
        page = client.get(BASE + "/user/page", params={"email": body["email"], "roleId": role}, headers=headers).json()["data"]
        assert page["total"] == 1
        assert len(page["list"][0]["roleNames"]) == 2
