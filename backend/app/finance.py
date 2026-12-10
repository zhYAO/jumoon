"""Read completed disbursements from the employee's authorized ledger."""
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, StringConstraints
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from app.iam.permissions import employee_access
from app.iam.scope import has_all_payment_scope, visible_employees

router = APIRouter(prefix="/admin-api/finance")
PROJECT = Annotated[Annotated[int, Field(gt=0)] | Literal["all"] | None, Query()]
CURRENCY = Annotated[Annotated[str, StringConstraints(pattern="^[A-Z]{3}$")] | Literal["all"] | None, Query()]
PAYMENT_PAGE_SIZE = 20
PAID_KEYWORD_MAX_LENGTH = 128
PAID_KEYWORD_MATCH = """(strpos(lower(paid.application_no),lower(:keyword))>0
    OR strpos(lower(paid.creator_name),lower(:keyword))>0)"""

# Operators can read only records they handled. Other enabled roles contribute
# their configured scopes. Viewing a project never grants its other payments.
SCOPE = visible_employees(operator_is_personal=True) + """, visible_paid AS (
    SELECT p.* FROM finance_paid_payment p
    WHERE p.applicant_id=:uid OR p.recorded_by=:uid
       OR p.applicant_id IN (SELECT id FROM visible_employee)
       OR p.recorded_by IN (SELECT id FROM visible_employee)
       OR EXISTS (SELECT 1 FROM viewer WHERE code='super_admin' OR data_scope=1)
)
"""


def shanghai_day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, ZoneInfo("Asia/Shanghai"))
    # The final representable local day still has a representable end in UTC.
    if day == date.max:
        return start, start.astimezone(timezone.utc) + timedelta(days=1)
    return start, start + timedelta(days=1)


def selection(db, uid, project, currency):
    params = {"uid": uid}
    projects = [dict(row) for row in db.execute(text("SELECT id,name FROM finance_project ORDER BY id")).mappings()]
    if project is None and projects:
        project = projects[0]["id"]
    if project not in (None, "all") and not any(row["id"] == project for row in projects):
        raise HTTPException(404, "项目不存在")
    params["project"] = None if project == "all" else project
    scope = "" if has_all_payment_scope(db, uid) else SCOPE
    table = "visible_paid" if scope else "finance_paid_payment"
    source = f" FROM {table} AS paid WHERE (cast(:project AS bigint) IS NULL OR paid.project_id=:project)"
    currencies = db.scalars(text(scope +
        "SELECT DISTINCT currency" + source + " ORDER BY currency"), params).all()
    if currency not in (None, "all") and currency not in currencies:
        raise HTTPException(404, "当前项目没有该币种的已付款记录")
    selected_currency = currency or next(iter(currencies), None)
    params["currency"] = None if selected_currency == "all" else selected_currency
    source += " AND (cast(:currency AS varchar) IS NULL OR paid.currency=:currency)"
    return scope, source, params, {"projects": projects, "currencies": currencies,
                    "projectId": project, "currency": selected_currency}


@router.get("/summary")
def summary(request: Request, projectId: PROJECT = None, currency: CURRENCY = None,
            db: Session = Depends(database)):
    user = employee_access(request, db, "finance:summary:query")
    scope, source, params, result = selection(db, user.id, projectId, currency)
    groups = db.execute(text(scope + """
        SELECT currency, to_char(paid_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM') AS month,
               method, sum(amount) AS amount, count(*) AS count
        """ + source + """
        GROUP BY GROUPING SETS ((currency,month),(currency,method),(currency))
        ORDER BY currency,month,method
    """), params)
    by_currency = {}
    result.update(months=[], methods=[], total="0.00", count=0)
    for row in groups:
        groups_for_currency = by_currency.setdefault(row.currency, {"months": [], "methods": []})
        amount = format(row.amount, ".2f")
        if row.month:
            groups_for_currency["months"].append({"name": row.month, "amount": amount})
        elif row.method:
            groups_for_currency["methods"].append({"name": row.method, "amount": amount})
        else:
            groups_for_currency.update(total=amount, count=row.count)
    result["byCurrency"] = [{"currency": code, **values} for code, values in by_currency.items()]
    if result["currency"] == "all":
        result["count"] = sum(group["count"] for group in result["byCurrency"])
    elif result["currency"] in by_currency:
        result.update(by_currency[result["currency"]])
    return {"code": 0, "data": result, "msg": ""}


@router.get("/paid-page")
def paid_page(request: Request, projectId: PROJECT = None, currency: CURRENCY = None,
              keyword: Annotated[str, Query(max_length=PAID_KEYWORD_MAX_LENGTH)] = "",
              method: Annotated[str, Query(max_length=100)] = "", paidOn: date | None = None,
              pageNo: Annotated[int, Query(ge=1, le=10000)] = 1, db: Session = Depends(database)):
    user = employee_access(request, db, "finance:paid:query")
    scope, source, params, result = selection(db, user.id, projectId, currency)
    result["methods"] = db.scalars(text(scope + "SELECT DISTINCT method" + source + " ORDER BY method"), params).all()
    params.update(keyword=keyword.strip(), method=method,
                  size=PAYMENT_PAGE_SIZE, offset=(pageNo-1)*PAYMENT_PAGE_SIZE)
    day_filter = ""
    if paidOn:
        params["day_start"], params["day_end"] = shanghai_day_bounds(paidOn)
        day_filter = " AND paid_at >= :day_start AND paid_at < :day_end"
    with_filtered = scope + ", " if scope else "WITH "
    rows = db.execute(text(with_filtered + """filtered AS (
        SELECT * """ + source + """
          AND (:method='' OR method=:method)""" + day_filter + """
          AND (:keyword='' OR """ + PAID_KEYWORD_MATCH + """)
    ), page AS (SELECT * FROM filtered ORDER BY paid_at DESC,id DESC LIMIT :size OFFSET :offset)
    SELECT totals.total,p.id,p.application_no AS "applicationNo",p.creator_name AS "creatorName",
           r.id AS "requestId", EXISTS (SELECT 1 FROM finance_request_file f WHERE f.request_id=r.id AND f.purpose='receipt') AS "hasReceipt",u.nickname AS applicant,
           p.project_id AS "projectId",p.currency,p.method,p.amount::text AS amount,p.paid_at AS "paidAt"
    FROM (SELECT count(*) AS total FROM filtered) totals LEFT JOIN page p ON true
    LEFT JOIN finance_request r ON r.application_no=p.application_no
    LEFT JOIN iam_user u ON u.id=p.applicant_id ORDER BY p.paid_at DESC,p.id DESC
    """), params).mappings().all()
    result.update(total=rows[0]["total"], list=[{k:v for k,v in row.items() if k!="total"}
                                                for row in rows if row["id"] is not None])
    return {"code": 0, "data": result, "msg": ""}
