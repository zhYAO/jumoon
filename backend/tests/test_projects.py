from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException, Request
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.db import engine
from app.iam.sessions import issue
from app.projects import ProjectCreate, create

from test_finance_and_reset import account, auth, role

PATH = "/admin-api/project"


def test_project_creation_retry_visibility_and_filter(employee):
    client,db,uid,login = employee
    headers = auth(client,login)
    body = {"name":"  June launch  ","requestId":str(uuid4())}
    created = client.post(PATH+"/create",headers=headers,json=body)
    assert created.status_code == 200
    assert client.post(PATH+"/create",headers=headers,json=body).json() == created.json()
    assert client.post(PATH+"/create",headers=headers,json={**body,"name":"different"}).status_code == 409
    assert client.post(PATH+"/create",headers=headers,json={**body,"name":" "}).status_code == 422
    uid2,login2 = account(db,"pm")
    second = auth(client,login2)
    duplicate = client.post(PATH+"/create",headers=second,json={"name":"June launch","requestId":str(uuid4())})
    assert duplicate.status_code == 409
    assert duplicate.json()["msg"] == "项目名称已存在，请使用其他名称"
    assert client.get(PATH+"/page", headers=second).json()["data"]["total"] == 0
    first = client.get(PATH+"/page",headers=headers,params={"name":"JUNE"}).json()["data"]
    assert first["total"] == 1 and first["list"][0]["name"] == "June launch"
    assert first["list"][0]["code"].startswith("JM-")
    role(db,uid2,"manager")
    assert client.get(PATH+"/page",headers=second).json()["data"]["total"] == 1
    _, finance_login = account(db,"finance")
    finance = auth(client,finance_login)
    assert client.get(PATH+"/page",headers=finance).status_code == 403
    assert client.post(PATH+"/create",headers=finance,json=body).status_code == 403


def test_project_input_strips_python_control_whitespace():
    assert ProjectCreate(name="\x1c\x1d项目\x1e\x1f", requestId=uuid4()).name == "项目"


def test_unicode_whitespace_in_historical_project_name(employee):
    client, db, uid, login = employee
    original = "\u00a0历史项目\u3000"
    db.execute(text("INSERT INTO finance_project(owner_id,name) VALUES (:uid,:name)"),
               {"uid":uid,"name":original})
    result = client.post(PATH+"/create", headers=auth(client,login),
                         json={"name":"历史项目","requestId":str(uuid4())})
    assert result.status_code == 409
    assert result.json()["msg"] == "项目名称已存在，请使用其他名称"
    assert db.scalar(text("SELECT name FROM finance_project WHERE owner_id=:uid"), {"uid":uid}) == original


@pytest.mark.parametrize("scenario", ["different", "same_name", "same_key"])
def test_concurrent_project_creation(scenario):
    with engine.begin() as conn:
        owners = [account(conn, "pm")[0] for _ in range(2)]
        requests = []
        for uid in owners:
            user = conn.execute(text("SELECT * FROM iam_user WHERE id=:id"), {"id":uid}).one()
            token = issue(conn, user)[0]["accessToken"]
            requests.append(Request({"type":"http","headers":[(b"authorization", ("Bearer "+token).encode())]}))

    try:
        first = ProjectCreate(name=uuid4().hex, requestId=uuid4())
        second = first if scenario == "same_key" else ProjectCreate(
            name=uuid4().hex if scenario == "different" else first.name, requestId=uuid4())
        ready = Barrier(2, timeout=10)

        def submit(data, request):
            with Session(engine) as db:
                connection = db.connection()
                connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")

                def before_insert(conn, cursor, statement, parameters, context, executemany):
                    if statement.startswith("INSERT INTO finance_project"):
                        ready.wait()

                # Both transactions must miss the retry lookup before either inserts.
                event.listen(connection, "before_cursor_execute", before_insert)
                if scenario == "different":
                    # Both unrelated inserts must finish while the other is still uncommitted.
                    event.listen(db, "before_commit", lambda session: ready.wait())
                try:
                    return create(data, request, db)["data"]
                except HTTPException as error:
                    assert (error.status_code, error.detail) == (409, "项目名称已存在，请使用其他名称")
                    return None

        with ThreadPoolExecutor(2) as pool:
            left = pool.submit(submit, first, requests[0])
            right = pool.submit(submit, second, requests[0 if scenario == "same_key" else 1])
            ids = [left.result(), right.result()]
        if scenario == "different":
            assert None not in ids and ids[0] != ids[1]
        elif scenario == "same_name":
            assert ids.count(None) == 1
        else:
            assert ids[0] is not None and ids[0] == ids[1]
    finally:
        with engine.begin() as conn:
            for table, column in [("finance_project","owner_id"), ("iam_session","user_id"),
                                  ("iam_user_role","user_id"), ("iam_user","id")]:
                conn.execute(text(f"DELETE FROM {table} WHERE {column}=ANY(:owners)"), {"owners": owners})
