from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError, TimeoutError

from app.db import database
from app.iam import auth, sessions
from app.iam.audit import client_ip
from app.main import app


@pytest.mark.parametrize(("peer", "forwarded", "expected"), [
    ("10.0.0.8", "2001:db8::0001", "2001:db8::1"),
    ("127.0.0.1", "8.8.4.4", "8.8.4.4"),
    ("8.8.8.8", "1.1.1.1", "8.8.8.8"),
    ("192.168.0.2", "invalid", "192.168.0.2"),
])
def test_client_ip(peer, forwarded, expected):
    request = Request({"type": "http", "client": (peer, 443),
                       "headers": [(b"x-real-ip", forwarded.encode())]})
    assert client_ip(request) == expected


def test_hash_parameters_and_overload(monkeypatch):
    encoded = sessions.hash_password("password")
    assert encoded.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert sessions.verify_password(encoded, "password") == (True, False)
    assert sessions.verify_password(encoded, "wrong") == (False, False)
    slots = Mock()
    slots.acquire.return_value = False
    monkeypatch.setattr(sessions, "_hash_slots", slots)
    for operation in (lambda: sessions.hash_password("password"),
                      lambda: sessions.verify_password(encoded, "password")):
        with pytest.raises(HTTPException) as error:
            operation()
        assert error.value.status_code == 429
        slots.acquire.assert_called_with(timeout=5)
    slots.release.assert_not_called()


def test_ip_limit_precedes_database_and_hash(monkeypatch):
    monkeypatch.setenv("APP_ORIGIN", "https://staff.test")
    monkeypatch.setattr(auth, "monotonic", lambda: 0)
    db = Mock()
    db.execute.return_value.one_or_none.return_value = None
    def provider():
        yield db
    monkeypatch.setitem(app.dependency_overrides, database, provider)
    verify = Mock(return_value=(False, False))
    monkeypatch.setattr(sessions, "verify_password", verify)
    with TestClient(app) as client:
        def attempt():
            return client.post(sessions.COOKIE_PATH + "/login",
                               headers={"Origin": "https://staff.test", "X-Jumoon-CSRF": "1"},
                               json={"email": "missing", "password": "wrong"})
        for _ in range(20):
            assert attempt().status_code == 401
        result = attempt()
    assert verify.call_count == db.execute.call_count == 20
    verify.assert_called_with(auth.dummy_hash, "wrong")
    assert result.status_code == 429 and result.json()["msg"] == "登录暂受限制，请稍后再试"
    auth.ip_failure("second-client")
    monkeypatch.setattr(auth, "monotonic", lambda: 300)
    auth.ip_failure("testclient")


@pytest.mark.parametrize("available", [True, False])
def test_health(monkeypatch, available):
    db = Mock()
    if not available:
        db.scalar.side_effect = RuntimeError()
    def provider():
        yield db
    monkeypatch.setitem(app.dependency_overrides, database, provider)
    with TestClient(app) as client:
        response = client.get("/admin-api/healthz")
    assert str(db.scalar.call_args.args[0]) == "SELECT 1"
    status = 200 if available else 503
    assert response.status_code == status
    assert response.json() == ({"code": 0, "msg": "", "data": {"status": "ok"}} if available else
                               {"code": 503, "msg": "服务不可用", "data": None})


@pytest.mark.parametrize(("failure", "status", "msg"), [
    (TimeoutError(), 503, "系统繁忙，请稍后重试"),
    ("55P03", 503, "当前操作竞争较忙，请稍后重试"),
    ("40P01", 503, "当前操作竞争较忙，请稍后重试"),
    ("57014", 504, "查询超时，请缩小筛选范围后重试"),
    (ValueError(), 500, "服务暂时异常，请稍后重试"),
])
def test_errors(monkeypatch, caplog, failure, status, msg):
    if isinstance(failure, str):
        cause = Exception()
        cause.sqlstate = failure
        failure = OperationalError(None, None, cause)
    def provider():
        raise failure
        yield
    monkeypatch.setitem(app.dependency_overrides, database, provider)
    with TestClient(app) as client:
        response = client.get(sessions.COOKIE_PATH + "/get-permission-info")
    assert response.status_code == status
    assert response.json() == {"code": status, "msg": msg, "data": None}
    assert response.headers["cache-control"] == "no-store"
    assert any(response.headers["x-request-id"] in record.message and record.exc_info for record in caplog.records)


def test_cleanup_failure_does_not_fail_login(monkeypatch):
    from contextlib import contextmanager

    user = SimpleNamespace(id=12, enabled=True, locked_until=None, password_hash=sessions.hash_password("password"),
                           must_change_password=True)
    main_db = Mock()
    main_db.execute.return_value.one_or_none.return_value = user
    @contextmanager
    def open_main(request):
        yield main_db
    monkeypatch.setattr(auth, "open_database", open_main)
    monkeypatch.setenv("APP_ORIGIN", "https://staff.test")
    cleanup = MagicMock()
    def broken(*args, **kwargs):
        main_db.commit.assert_called_once()
        raise RuntimeError("cleanup failed")
    cleanup.return_value.__enter__.return_value.execute.side_effect = broken
    monkeypatch.setattr(sessions, "Session", cleanup)
    monkeypatch.setattr(sessions, "_next_cleanup", 0)
    with TestClient(app) as client:
        response = client.post(sessions.COOKIE_PATH + "/login", json={"email": "staff", "password": "password"},
                               headers={"Origin": "https://staff.test", "X-Jumoon-CSRF": "1"})
    assert response.status_code == 200 and response.json()["data"]["accessToken"]
    transaction = cleanup.return_value.__enter__.return_value.begin.return_value
    assert transaction.__exit__.call_args.args[0] is RuntimeError
    main_db.rollback.assert_not_called()


def test_cleanup_batch_and_rollback(monkeypatch):
    factory = MagicMock()
    db = factory.return_value.__enter__.return_value
    monkeypatch.setattr(sessions, "Session", factory)
    monkeypatch.setattr(sessions, "_next_cleanup", 0)
    files = Mock(side_effect=ValueError("cleanup"))
    monkeypatch.setattr(sessions, "cleanup_superseded_files", files)
    sessions.maybe_cleanup_expired()
    sessions.maybe_cleanup_expired()
    factory.assert_called_once_with(sessions.engine)
    files.assert_called_once_with(db, limit=5)
    assert len(db.execute.call_args_list) == 2
    assert all("LIMIT 500" in str(call.args[0]) for call in db.execute.call_args_list)
    assert db.begin.return_value.__exit__.call_args.args[0] is ValueError
