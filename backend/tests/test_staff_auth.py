"""Exercise the HTTP contract on migrated PostgreSQL, rolling each test transaction back."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.main import app
from app.iam.accounts import reset_password, set_employee_enabled
from app.iam.sessions import COOKIE, COOKIE_PATH


def login(client, credentials):
    response = client.post(COOKIE_PATH + "/login", json=credentials)
    assert response.status_code == 200, response.text
    token = response.json()["data"]
    assert "refreshToken" not in token
    headers = {"Authorization": "Bearer " + token["accessToken"]}
    if token["mustChangePassword"]:
        assert "permissionInfo" not in token
    else:
        assert token["permissionInfo"] == info(client, headers).json()["data"]
    return headers


def info(client, headers):
    return client.get(COOKIE_PATH + "/get-permission-info", headers=headers)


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
    assert refreshed.json()["data"]["permissionInfo"] == data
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
    assert "permissionInfo" not in client.post(COOKIE_PATH + "/refresh-token").json()["data"]
    result = client.post(COOKIE_PATH + "/change-password", headers=auth,
                         json={"oldPassword": credentials["password"], "newPassword": uuid4().hex})
    assert result.status_code == 200 and not result.json()["data"]["mustChangePassword"]
    assert info(client, auth).status_code == 401
    current = info(client, {"Authorization": "Bearer " + result.json()["data"]["accessToken"]})
    assert result.json()["data"]["permissionInfo"] == current.json()["data"]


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


def test_single_statement_business_access(employee):
    from fastapi import HTTPException, Request
    from app.iam.permissions import AUDIT_QUERY, ROLE_QUERY, authorized_employee

    client, db, uid, credentials = employee
    token = login(client, credentials)["Authorization"]
    req = Request({"type": "http", "headers": [(b"authorization", token.encode())]})
    role_id = db.scalar(text("SELECT role_id FROM iam_user_role WHERE user_id=:id"), {"id": uid})
    root = db.scalar(text("INSERT INTO iam_menu(name,kind,path) VALUES ('根',1,'/root') RETURNING id"))
    parent = db.scalar(text("INSERT INTO iam_menu(name,kind,path,parent_id) VALUES ('组',1,'group',:p) RETURNING id"),
                       {"p": root})
    leaf = db.scalar(text("""INSERT INTO iam_menu(name,kind,path,parent_id,permission)
        VALUES ('子',2,'child',:p,'test:read') RETURNING id"""), {"p": parent})
    db.execute(text("""INSERT INTO iam_role_menu SELECT :role,id FROM iam_menu
        WHERE permission IN (:audit,:role_query) OR id=:leaf ON CONFLICT DO NOTHING"""),
        {"role": role_id, "audit": AUDIT_QUERY, "role_query": ROLE_QUERY, "leaf": leaf})

    def check(permission, status=200):
        statements = []
        def count(*args):
            statements.append(args[2])
        event.listen(db, "before_cursor_execute", count)
        try:
            if status == 200:
                assert authorized_employee(req, db, permission)[0].id == uid
            else:
                with pytest.raises(HTTPException) as denied:
                    authorized_employee(req, db, permission)
                assert denied.value.status_code == status
            assert len(statements) == 1
        finally:
            event.remove(db, "before_cursor_execute", count)

    check("test:read")
    check(AUDIT_QUERY, 403)
    check(ROLE_QUERY, 403)
    db.execute(text("UPDATE iam_menu SET enabled=false WHERE id=:id"), {"id": root})
    check("test:read", 403)
    db.execute(text("UPDATE iam_user_role SET role_id=(SELECT id FROM iam_role WHERE code='super_admin') "
                    "WHERE user_id=:uid"), {"uid": uid})
    check("test:read")
    db.execute(text("UPDATE iam_user SET must_change_password=true WHERE id=:id"), {"id": uid})
    check("test:read", 403)
    db.execute(text("DELETE FROM iam_session WHERE user_id=:id"), {"id": uid})
    check("test:read", 401)


def test_login_upgrades_legacy_hash(employee):
    from argon2 import PasswordHasher
    from app.iam import sessions

    client, db, uid, credentials = employee
    legacy = PasswordHasher().hash(credentials["password"])
    db.execute(text("UPDATE iam_user SET password_hash=:hash WHERE id=:id"), {"hash": legacy, "id": uid})
    login(client, credentials)
    hashed = db.scalar(text("SELECT password_hash FROM iam_user WHERE id=:id"), {"id": uid})
    assert hashed != legacy and sessions.verify_password(hashed, credentials["password"]) == (True, False)


def test_login_during_admin_reset(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from argon2 import PasswordHasher
    from app.db import database, engine
    from app.iam import sessions
    from test_finance_and_reset import account, RESET

    origin = "https://staff.test"
    monkeypatch.setenv("APP_ORIGIN", origin)
    monkeypatch.setitem(app.dependency_overrides, database, database)
    with engine.begin() as db:
        actor, admin = account(db, "manager")
        target, credentials = account(db, "bd")
        db.execute(text("UPDATE iam_user SET password_hash=:hash WHERE id=:id"),
                   {"hash": PasswordHasher().hash(credentials["password"]), "id": target})
    try:
        with TestClient(app, base_url=origin, headers={"Origin": origin, "X-Jumoon-CSRF": "1"}) as client:
            headers = login(client, admin)
            verified, resume = Event(), Event()
            verify = sessions.verify_password
            def pause(encoded, plain):
                result = verify(encoded, plain)
                assert engine.pool.checkedout() == 0
                verified.set()
                assert resume.wait(10)
                return result
            monkeypatch.setattr(sessions, "verify_password", pause)
            new_password = uuid4().hex
            with ThreadPoolExecutor(1) as pool:
                pending = pool.submit(client.post, COOKIE_PATH + "/login", json=credentials)
                try:
                    assert verified.wait(10)
                    assert client.put(RESET, headers=headers, json={"id": target, "password": new_password}).status_code == 200
                finally:
                    resume.set()
                assert pending.result().status_code == 401
            with engine.connect() as db:
                stored = db.scalar(text("SELECT password_hash FROM iam_user WHERE id=:id"), {"id": target})
                assert verify(stored, new_password) == (True, False)
    finally:
        with engine.begin() as db:
            db.execute(text("DELETE FROM iam_operation_log WHERE actor_id=:id"), {"id": actor})
            for table, key in (("iam_session","user_id"), ("iam_user_role","user_id"), ("iam_user","id")):
                db.execute(text(f"DELETE FROM {table} WHERE {key}=ANY(:ids)"), {"ids": [actor, target]})


def test_cleanup_limits_and_active_download(employee, monkeypatch):
    from app.iam import sessions
    from app.payment_files import acquire_reader, release_reader

    _, conn, uid, _ = employee
    conn.execute(text("""
        WITH inserted AS (
            INSERT INTO iam_session SELECT gen_random_uuid(), :uid, gen_random_uuid()::text,
                timestamp '1970-01-01' FROM generate_series(1,501) RETURNING id
        )
        INSERT INTO iam_access SELECT gen_random_uuid()::text,id,timestamp '1970-01-01' FROM inserted
    """), {"uid": uid})
    files = list(conn.scalars(text("""
        INSERT INTO finance_file(filename,media_type,size_bytes,sha256,superseded_at)
        SELECT 'a','application/pdf',0,'test',timestamp '1970-01-01' FROM generate_series(1,7) RETURNING id
    """)))
    monkeypatch.setattr(sessions, "Session", lambda _: Session(conn, join_transaction_mode="create_savepoint"))
    monkeypatch.setattr(sessions, "_next_cleanup", 0)
    acquire_reader(files[0])
    try:
        sessions.maybe_cleanup_expired()
        assert conn.scalar(text("SELECT count(*) FROM iam_session WHERE user_id=:id"), {"id": uid}) == 1
        assert conn.scalar(text("SELECT count(*) FROM iam_access a JOIN iam_session s ON s.id=a.session_id "
                                "WHERE s.user_id=:id"), {"id": uid}) == 1
        remaining = list(conn.scalars(text("SELECT id FROM finance_file WHERE id=ANY(:files)"), {"files": files}))
        assert len(remaining) == 2 and files[0] in remaining
    finally:
        release_reader(files[0])
