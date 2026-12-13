from base64 import b64decode
from datetime import datetime, timedelta
from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import text

from test_finance_and_reset import PAID, auth, role

EXPORT = "/admin-api/finance/excel/export"


@pytest.mark.parametrize("day,first,next_day", [
    ("2024-02-29", "2024-02-28T16:00Z", "2024-02-29T16:00Z"),
    ("1991-04-14", "1991-04-13T16:00Z", "1991-04-14T15:00Z"),
    ("1991-09-15", "1991-09-14T15:00Z", "1991-09-15T16:00Z"),
])
def test_paid_on_matches_shanghai_calendar_day_in_list_and_export(employee, day, first, next_day):
    client, db, uid, login = employee
    role(db, uid, "finance")
    headers = auth(client, login)
    db.execute(text("SET LOCAL TIME ZONE 'America/New_York'"))
    project = db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES ('历史付款',:uid) RETURNING id"),
                        {"uid": uid})
    start = datetime.fromisoformat(first)
    end = datetime.fromisoformat(next_day)
    tick = timedelta(microseconds=1)
    bounds = {"before": start - tick, "first": start, "last": end - tick, "after": end}
    db.execute(text("""
        WITH request AS (
            INSERT INTO finance_request(application_no,project_id,applicant_id,creator_name,
                                        amount,currency,method,payee_info,state)
            VALUES (:number,:project,:uid,'收款人',1,'USD','Bank','资料','paid') RETURNING *
        )
        INSERT INTO finance_paid_payment(application_no,project_id,applicant_id,creator_name,
                                         amount,currency,method,recorded_by,paid_at)
        SELECT application_no,project_id,applicant_id,creator_name,amount,currency,method,:uid,:stamp FROM request
    """), [dict(number=key, stamp=stamp, uid=uid, project=project) for key, stamp in bounds.items()])

    params = {"projectId": project, "paidOn": day}
    page = client.get(PAID, headers=headers, params=params).json()["data"]
    assert page["total"] == 2
    assert [row["applicationNo"] for row in page["list"]] == ["last", "first"]
    export = client.get(EXPORT, headers=headers, params={**params, "view": "paid"}).json()["data"]
    book = load_workbook(BytesIO(b64decode(export["content"])), read_only=True)
    try:
        assert sorted(row[0] for row in book.active.iter_rows(min_row=2, values_only=True)) == ["first", "last"]
    finally:
        book.close()


@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31"])
def test_paid_on_accepts_entire_date_domain(employee, day):
    client, db, uid, login = employee
    role(db, uid, "finance")
    headers = auth(client, login)
    assert client.get(PAID, headers=headers, params={"paidOn": day}).json()["data"]["total"] == 0
    assert client.get(EXPORT, headers=headers, params={"view": "paid", "paidOn": day}).status_code == 200


def test_paid_on_bounds_can_use_project_currency_index(employee):
    from app.finance import PAID_ON_RANGE

    _, db, _, _ = employee
    # A tiny fixture normally favors a sequential scan. Check eligibility, not planner cost.
    db.execute(text("SET LOCAL enable_seqscan = off"))
    plan = db.scalars(text("""
        EXPLAIN SELECT paid.id FROM finance_paid_payment paid
        WHERE paid.project_id=1 AND paid.currency='USD' AND """ + PAID_ON_RANGE
    ), {"day": datetime(2024, 2, 29).date()})
    assert any("Index Cond" in line and "paid_at >=" in line and "paid_at <" in line for line in plan)
