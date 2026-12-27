"""Read completed disbursements from the employee's authorized ledger."""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, StringConstraints
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from app.iam.permissions import authorized_employee, can_delete_payment, employee_access
from app.iam.scope import visible_employees

router = APIRouter(prefix="/admin-api/finance")
PROJECT = Annotated[Annotated[int, Field(gt=0)] | Literal["all"] | None, Query()]
CURRENCY = Annotated[Annotated[str, StringConstraints(pattern="^[A-Z]{3}$")] | Literal["all"] | None, Query()]
PAYMENT_PAGE_SIZE = 10
PAID_KEYWORD_MAX_LENGTH = 128
PAID_KEYWORD_MATCH = """(strpos(lower(paid.application_no),lower(:keyword))>0
    OR strpos(lower(paid.creator_name),lower(:keyword))>0)"""

# The dashboard and workbook still apply the employee scope. Payment management
# grants read access across the ledger, independently of review or export rights.
# Keep the immutable settlement for audit but exclude deleted requests from every read.
ACTIVE_PAID = """SELECT p.* FROM finance_paid_payment p
    WHERE NOT EXISTS (SELECT FROM finance_request r
                      WHERE r.application_no=p.application_no AND r.deleted_at IS NOT NULL)"""
ALL_PAID = "WITH visible_paid AS (" + ACTIVE_PAID + ") "
SCOPE = visible_employees(operator_is_personal=True) + ", visible_paid AS (" + ACTIVE_PAID + """
    AND (p.applicant_id=:uid OR p.recorded_by=:uid
       OR p.applicant_id IN (SELECT id FROM visible_employee)
       OR p.recorded_by IN (SELECT id FROM visible_employee)
       OR EXISTS (SELECT 1 FROM viewer WHERE code='super_admin' OR data_scope=1))
)
"""
PROJECT_SELECTION = " FROM visible_paid AS paid WHERE (cast(:project AS bigint) IS NULL OR paid.project_id=:project)"
SELECTION = PROJECT_SELECTION + " AND (cast(:currency AS varchar) IS NULL OR paid.currency=:currency)"


def selection(db, uid, project, currency, *, scope):
    params = {"uid": uid}
    projects = [dict(row) for row in db.execute(text("SELECT id,name FROM finance_project WHERE deleted_at IS NULL ORDER BY id")).mappings()]
    if project is None:
        project = "all"
    if project != "all" and not any(row["id"] == project for row in projects):
        raise HTTPException(404, "项目不存在")
    params["project"] = None if project == "all" else project
    # Build the catalog before applying a single currency filter. A new settlement
    # appends its currency to the dashboard, even when backdated on import.
    currencies = []
    # An unfiltered dashboard already reads every currency in its subtotal query.
    if scope != SCOPE or currency not in (None, "all"):
        order = "min(paid.id)" if scope == SCOPE else "paid.currency"
        currencies = db.scalars(text(scope + "SELECT paid.currency" + PROJECT_SELECTION +
            " GROUP BY paid.currency ORDER BY " + order), params).all()
    if currency not in (None, "all") and currency not in currencies:
        raise HTTPException(404, "当前项目没有该币种的已付款记录")
    selected_currency = currency or "all"
    params["currency"] = None if selected_currency == "all" else selected_currency
    return params, {"projects": projects, "currencies": currencies,
                    "projectId": project, "currency": selected_currency}


@router.get("/summary")
def summary(request: Request, projectId: PROJECT = None, currency: CURRENCY = None,
            db: Session = Depends(database)):
    user = employee_access(request, db, "finance:summary:query")
    params, result = selection(db, user.id, projectId, currency, scope=SCOPE)
    groups = db.execute(text(SCOPE + """
        SELECT currency, to_char(paid_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM') AS month,
               method, sum(amount) AS amount, count(*) AS count, min(paid.id) AS first_id
        """ + SELECTION + """
        GROUP BY GROUPING SETS ((currency,month),(currency,method),(currency))
        ORDER BY currency,month,method
    """), params)
    by_currency = {}
    first_payments = []
    result.update(months=[], methods=[], total="0.00", count=0)
    for row in groups:
        groups_for_currency = by_currency.setdefault(row.currency, {"months": [], "methods": []})
        amount = format(row.amount, ".2f")
        if row.month:
            groups_for_currency["months"].append({"name": row.month, "amount": amount})
        elif row.method:
            groups_for_currency["methods"].append({"name": row.method, "amount": amount, "count": row.count})
        else:
            groups_for_currency.update(total=amount, count=row.count)
            first_payments.append((row.first_id, row.currency))
    result["byCurrency"] = [{"currency": code, **values} for code, values in by_currency.items()]
    if result["currency"] == "all":
        result["currencies"] = [code for _, code in sorted(first_payments)]
        result["count"] = sum(group["count"] for group in result["byCurrency"])
    elif result["currency"] in by_currency:
        result.update(by_currency[result["currency"]])
    return {"code": 0, "data": result, "msg": ""}


@router.get("/paid-page")
def paid_page(request: Request, projectId: PROJECT = None, currency: CURRENCY = None,
              keyword: Annotated[str, Query(max_length=PAID_KEYWORD_MAX_LENGTH)] = "",
              method: Annotated[str, Query(max_length=100)] = "", paidOn: date | None = None,
              pageNo: Annotated[int, Query(ge=1, le=10000000)] = 1,
              pageSize: Annotated[int, Query(ge=1, le=100)] = PAYMENT_PAGE_SIZE, db: Session = Depends(database)):
    user, info = authorized_employee(request, db, "finance:paid:query")
    params, result = selection(db, user.id, projectId, currency, scope=ALL_PAID)
    result["methods"] = db.scalars(text(ALL_PAID + "SELECT DISTINCT method" + SELECTION + " ORDER BY method"), params).all()
    params.update(keyword=keyword.strip(), method=method, day=paidOn,
                  size=pageSize, offset=(pageNo-1)*pageSize)
    rows = db.execute(text(ALL_PAID + """, filtered AS (
        SELECT * """ + SELECTION + """
          AND (:method='' OR method=:method)
          AND (cast(:day AS date) IS NULL OR (paid_at AT TIME ZONE 'Asia/Shanghai')::date=:day)
          AND (:keyword='' OR """ + PAID_KEYWORD_MATCH + """)
    ), page AS (SELECT * FROM filtered ORDER BY paid_at DESC,id DESC LIMIT :size OFFSET :offset)
    SELECT totals.total,p.id,p.application_no AS "applicationNo",p.creator_name AS "creatorName",
           r.id AS "requestId",r.version,r.applicant_id,r.cooperation_date AS "cooperationDate",
           r.cooperation_completed_date AS "cooperationCompletedDate",coalesce(r.payee_name,p.creator_name) AS "payeeName",
           EXISTS (SELECT 1 FROM finance_request_file f WHERE f.request_id=r.id AND f.purpose='receipt') AS "hasReceipt",u.nickname AS applicant,
           p.project_id AS "projectId",p.currency,p.method,p.amount::text AS amount,p.paid_at AS "paidAt"
    FROM (SELECT count(*) AS total FROM filtered) totals LEFT JOIN page p ON true
    LEFT JOIN finance_request r ON r.application_no=p.application_no AND r.deleted_at IS NULL
    LEFT JOIN iam_user u ON u.id=p.applicant_id ORDER BY p.paid_at DESC,p.id DESC
    """), params).mappings().all()
    items = [dict(row) for row in rows if row["id"] is not None]
    for item in items:
        item.pop("total")
        applicant = item.pop("applicant_id")
        item["canDelete"] = applicant is not None and can_delete_payment(user, info, applicant, "paid")
    result.update(total=rows[0]["total"], list=items)
    return {"code": 0, "data": result, "msg": ""}
