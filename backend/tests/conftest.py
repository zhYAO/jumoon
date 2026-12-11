from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database, engine
from app.iam.sessions import hasher
from app.main import app


@pytest.fixture(autouse=True)
def isolated_login_failures(monkeypatch):
    from collections import deque
    from app.iam import auth

    monkeypatch.setattr(auth, "_failures", deque())
    monkeypatch.setattr(auth, "_counts", {})


@pytest.fixture
def employee(monkeypatch):
    origin = "https://staff.test"
    monkeypatch.setenv("APP_ORIGIN", origin)
    email = f"{uuid4().hex}@example.test"
    password = uuid4().hex
    with engine.connect() as connection, connection.begin() as outer:
        def test_database():
            with Session(connection, join_transaction_mode="create_savepoint") as db:
                yield db

        app.dependency_overrides[database] = test_database
        uid = connection.scalar(text("""
            INSERT INTO iam_user(email,nickname,password_hash,must_change_password)
            VALUES (:email,'验收员工',:hash,false) RETURNING id
        """), {"email": email, "hash": hasher.hash(password)})
        connection.execute(text("""INSERT INTO iam_user_role(user_id,role_id)
                                  SELECT :uid,id FROM iam_role WHERE code='bd'"""), {"uid": uid})
        try:
            with TestClient(app, base_url=origin, headers={"Origin": origin, "X-Jumoon-CSRF": "1"}) as client:
                yield client, connection, uid, {"email": email, "password": password}
        finally:
            app.dependency_overrides.pop(database)
            outer.rollback()
