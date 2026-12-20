"""Exercise the HTTP contract on migrated PostgreSQL, rolling each test transaction back."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.main import app
from app.iam.accounts import reset_password, set_employee_enabled
from app.iam.sessions import COOKIE, COOKIE_PATH


def login(client, credentials):
    response = client.post(COOKIE_PATH + "/login", json=credentials)
    assert response.status_code == 200, response.text
    token = response.json()["data"]
    assert "refreshToken" not in token
    return {"Authorization": "Bearer " + token["accessToken"]}


def info(client, headers):
    return client.get(COOKIE_PATH + "/get-permission-info", headers=headers)


def test_guest_refresh_does_not_query_the_database(employee, monkeypatch):
    client, *_ = employee

    def unexpected_query(*args, **kwargs):
        pytest.fail("A guest has no refresh token to look up")

    monkeypatch.setattr(Session, "execute", unexpected_query)
    path = COOKIE_PATH + "/refresh-token"
    assert client.post(path, headers={"Origin": "https://other.test"}).status_code == 403
    for headers in ({}, {"Cookie": f"{COOKIE}="}):
        response = client.post(path, headers=headers)
        assert response.status_code == 401
        assert response.json() == {"code": 401, "msg": "登录已过期，请重新登录", "data": None}
        assert "set-cookie" not in response.headers


def test_zero_menu_refresh_and_logout(employee):
    client, db, uid, credentials = employee
    rid = db.scalar(text("INSERT INTO iam_role(code) VALUES (:code) RETURNING id"), {"code": uuid4().hex})
    db.execute(text("UPDATE iam_user_role SET role_id=:rid WHERE user_id=:uid"), {"uid": uid, "rid": rid})
    auth = login(client, credentials)
    first_cookie = client.cookies.get(COOKIE)
    permissions = info(client, auth)
    data = permissions.json()["data"]
    assert data["user"]["email"] == credentials["email"] and data["menus"] == []
    assert permissions.headers["cache-control"] == "no-store"
    blocked = client.post(COOKIE_PATH + "/logout", headers={"Origin": "https://other.test"})
    assert blocked.status_code == 403
    refreshed = client.post(COOKIE_PATH + "/refresh-token")
    assert refreshed.status_code == 200
    assert client.cookies.get(COOKIE) != first_cookie
    for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=" + COOKIE_PATH):
        assert attribute in refreshed.headers["set-cookie"]
    assert info(client, auth).status_code == 200
    assert client.post(COOKIE_PATH + "/logout").json()["data"]
    assert client.post(COOKIE_PATH + "/logout").status_code == 200
    assert info(client, auth).status_code == 401
    assert client.post(COOKIE_PATH + "/refresh-token").status_code == 401


def test_role_grants_are_ordered_and_disabled_roles_are_excluded(employee):
    client, db, uid, credentials = employee
    rid = db.scalar(text("INSERT INTO iam_role(code) VALUES (:code) RETURNING id"), {"code": uuid4().hex})
    db.execute(text("UPDATE iam_user_role SET role_id=:rid WHERE user_id=:uid"), {"uid": uid, "rid": rid})
    group = db.scalar(text("INSERT INTO iam_menu(name,kind,path) VALUES ('系统',1,'/system') RETURNING id"))
    second = db.scalar(text("INSERT INTO iam_role(code) VALUES (:code) RETURNING id"), {"code": uuid4().hex})
    db.execute(text("INSERT INTO iam_user_role VALUES (:uid,:rid)"), {"uid": uid, "rid": second})
    for path, rank, role in [("user", 2, rid), ("dept", 1, second)]:
        mid = db.scalar(text("""
            INSERT INTO iam_menu(name,kind,path,parent_id,sort,permission)
            VALUES (:path,2,:path,:parent,:rank,:path) RETURNING id
        """), {"path": path, "parent": group, "rank": rank})
        db.execute(text("INSERT INTO iam_role_menu VALUES (:rid,:mid)"), {"rid": role, "mid": mid})
    auth = login(client, credentials)
    data = info(client, auth).json()["data"]
    assert data["permissions"] == ["dept", "user"]
    assert [row["path"] for row in data["menus"][0]["children"]] == ["dept", "user"]
    db.execute(text("UPDATE iam_role SET enabled=false WHERE id=:rid"), {"rid": rid})
    remaining = info(client, auth).json()["data"]
    assert remaining["permissions"] == ["dept"]
    assert [m["path"] for m in remaining["menus"][0]["children"]] == ["dept"]


def test_restricted_session_changes_password(employee):
    client, db, uid, credentials = employee
    db.execute(text("UPDATE iam_user SET must_change_password=true WHERE id=:uid"), {"uid": uid})
    auth = login(client, credentials)
    assert info(client, auth).status_code == 403
    result = client.post(COOKIE_PATH + "/change-password", headers=auth,
                         json={"oldPassword": credentials["password"], "newPassword": uuid4().hex})
    assert result.status_code == 200 and not result.json()["data"]["mustChangePassword"]
    assert info(client, auth).status_code == 401
    assert info(client, {"Authorization": "Bearer " + result.json()["data"]["accessToken"]}).status_code == 200


def test_disabled_and_throttled_login(employee):
    client, db, uid, credentials = employee
    db.execute(text("UPDATE iam_user SET enabled=false WHERE id=:uid"), {"uid": uid})
    assert client.post(COOKIE_PATH + "/login", json=credentials).status_code == 403
    for _ in range(5):
        assert client.post(COOKIE_PATH + "/login", json={**credentials, "password": "wrong"}).status_code == 401
    assert client.post(COOKIE_PATH + "/login", json=credentials).status_code == 429


def test_mvp_preset_roles(employee):
    _, db, _, _ = employee
    expected = {"super_admin", "manager", "pm", "bd", "operator", "finance"}
    codes = set(db.scalars(text("SELECT code FROM iam_role")))
    assert expected <= codes and "executive" not in codes


def test_sign_out_only_ends_current_device(employee):
    first, _, _, credentials = employee
    with TestClient(app, base_url="https://staff.test", headers={
        "Origin": "https://staff.test", "X-Jumoon-CSRF": "1",
    }) as second:
        first_access = login(first, credentials)
        second_access = login(second, credentials)
        assert first.post(COOKIE_PATH + "/logout").status_code == 200
        assert info(first, first_access).status_code == 401
        assert first.post(COOKIE_PATH + "/refresh-token").status_code == 401
        assert info(second, second_access).status_code == 200
        assert second.post(COOKIE_PATH + "/refresh-token").status_code == 200


@pytest.mark.parametrize("reset", [True, False], ids=["reset_password", "disable"])
def test_account_mutation_revokes_both_devices_on_commit(employee, reset):
    first, connection, uid, credentials = employee
    replacement = uuid4().hex
    with TestClient(app, base_url="https://staff.test", headers={
        "Origin": "https://staff.test", "X-Jumoon-CSRF": "1",
    }) as second:
        devices = [(client, login(client, credentials)) for client in (first, second)]
        with Session(connection, join_transaction_mode="create_savepoint") as db, db.begin():
            if reset:
                reset_password(db, uid, replacement)
            else:
                set_employee_enabled(db, uid, enabled=False)
        for client, access in devices:
            assert info(client, access).status_code == 401
            assert client.post(COOKIE_PATH + "/refresh-token").status_code == 401
        assert first.post(COOKIE_PATH + "/login", json=credentials).status_code == (401 if reset else 403)
        if reset:
            response = first.post(COOKIE_PATH + "/login", json={**credentials, "password": replacement})
            assert response.status_code == 200 and response.json()["data"]["mustChangePassword"]


def test_rolled_back_disable_preserves_account_and_sessions(employee):
    client, connection, uid, credentials = employee
    access = login(client, credentials)
    with Session(connection, join_transaction_mode="create_savepoint") as db:
        set_employee_enabled(db, uid, enabled=False)
        db.rollback()
    assert info(client, access).status_code == 200
    assert client.post(COOKIE_PATH + "/refresh-token").status_code == 200
