import json
import re
from pathlib import Path

import pytest
from sqlalchemy import event, text

from app.main import app
from test_finance_and_reset import AUTH, auth, role


def test_staff_routes_match_enabled_super_admin_menu(employee):
    client, db, uid, login = employee
    role(db, uid, "super_admin")
    info = client.get(AUTH + "/get-permission-info", headers=auth(client, login)).json()["data"]

    def pages(nodes, parent=""):
        for node in nodes:
            path = node["path"]
            if not path.startswith("/"):
                path = f"{parent}/{path}"
            if node["children"]:
                yield from pages(node["children"], path)
            else:
                yield path, node["name"]

    routes = Path(__file__).resolve().parents[2] / "config/staffRoutes.json"
    expected = [(route["path"], route["name"]) for route in json.loads(routes.read_text())]
    assert sorted(pages(info["menus"])) == sorted(expected)


@pytest.mark.parametrize("invalid", [{"Origin": "https://other.test"}, {"X-Jumoon-CSRF": ""}])
def test_writes_require_origin_and_csrf_before_processing(employee, invalid):
    client, _, _, _ = employee
    paths = app.openapi()["paths"]
    writes = [(path, verb) for path, methods in paths.items()
              for verb in methods if verb in {"post", "put", "patch", "delete"}]
    assert writes
    for path, verb in writes:
        url = re.sub(r"{[^}]+}", "1", path)
        response = client.request(verb, url, headers=invalid, json={})
        assert response.status_code == 403, (verb, path)
        assert response.json() == {"code": 403, "msg": "请求来源无效", "data": None}
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-request-id"]


def test_directory_query_count_does_not_grow_with_page_size(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    headers = auth(client, login)
    db.execute(text("""
        WITH staff AS (
            INSERT INTO iam_user(email,nickname,password_hash)
            SELECT 'page-' || n || '@example.test','查询预算','fixture' FROM generate_series(1,50) n
            RETURNING id
        )
        INSERT INTO iam_user_role SELECT staff.id,r.id FROM staff CROSS JOIN iam_role r WHERE r.code='bd'
    """))
    queries = []

    @event.listens_for(db, "before_cursor_execute")
    def record(conn, cursor, statement, *args):
        queries.append(statement)

    def count(size):
        queries.clear()
        response = client.get("/admin-api/system/user/page", headers=headers,
                              params={"pageSize": size, "nickname": "查询预算"})
        page = response.json()["data"]
        assert page["total"] == 50 and len(page["list"]) == size
        assert all(row["roleIds"] for row in page["list"])
        return len(queries)

    try:
        small = count(10)
        assert 0 < count(50) <= small
    finally:
        event.remove(db, "before_cursor_execute", record)


def test_payment_fields_reject_invalid_money_and_currency():
    from pydantic import ValidationError

    from app.payment_forms import PaymentFields

    fields = dict(projectId=1, creatorName="收款人", amount="0.01", currency="USD", method="Bank", payeeInfo="资料")
    assert str(PaymentFields(**fields).amount) == "0.01"
    for value in ["0", "-1", "0.001", "10000000000000000.00", "NaN", "Infinity"]:
        with pytest.raises(ValidationError, match="amount"):
            PaymentFields(**{**fields, "amount": value})
    with pytest.raises(ValidationError, match="currency"):
        PaymentFields(**{**fields, "currency": "XXX"})
