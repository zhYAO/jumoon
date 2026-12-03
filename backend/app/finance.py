"""Read completed disbursements from the employee's authorized ledger."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from app.iam.scope import visible_employees
from app.iam.users import employee_access

router = APIRouter(prefix="/admin-api/finance")
PROJECT = Annotated[int | None, Query(gt=0)]
CURRENCY = Annotated[str | None, Query(pattern="^[A-Z]{3}$")]

# Operators can read only records they handled. Other enabled roles contribute
# their configured scopes. Viewing a project never grants its other payments.
SCOPE = visible_employees(operator_is_personal=True) + """, visible_paid AS (
    SELECT p.* FROM finance_paid_payment p
    WHERE p.applicant_id=:uid OR p.recorded_by=:uid
       OR p.applicant_id IN (SELECT id FROM visible_employee)
       OR p.recorded_by IN (SELECT id FROM visible_employee)
       OR EXISTS (SELECT 1 FROM viewer WHERE code='super_admin' OR data_scope=1)
), projects AS (
    SELECT p.id,p.name FROM finance_project p
    WHERE p.owner_id=:uid OR p.owner_id IN (SELECT id FROM visible_employee)
       OR p.id IN (SELECT project_id FROM visible_paid)
)
"""
SELECTION = " FROM visible_paid WHERE project_id=:project AND currency=:currency"


def selection(db, uid, project, currency):
    params = {"uid": uid}
    projects = [dict(row) for row in db.execute(text(SCOPE +
        "SELECT id,name FROM projects ORDER BY id"), params).mappings()]
    if project is None and projects:
        project = projects[0]["id"]
    if project is not None and not any(row["id"] == project for row in projects):
        raise HTTPException(404, "项目不存在或不在可见范围内")
    params["project"] = project
    currencies = db.scalars(text(SCOPE +
        "SELECT DISTINCT currency FROM visible_paid WHERE project_id=:project ORDER BY currency"), params).all()
    if currency and currency not in currencies:
        raise HTTPException(404, "当前项目没有该币种的已付款记录")
    params["currency"] = currency or next(iter(currencies), None)
    return params, {"projects": projects, "currencies": currencies,
                    "projectId": project, "currency": params["currency"]}


@router.get("/summary")
def summary(request: Request, projectId: PROJECT = None, currency: CURRENCY = None,
            db: Session = Depends(database)):
    user = employee_access(request, db, "finance:summary:query")
    params, result = selection(db, user.id, projectId, currency)
    groups = db.execute(text(SCOPE + """
        SELECT to_char(paid_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM') AS month,
               method, sum(amount) AS amount, count(*) AS count
        """ + SELECTION + """
        GROUP BY GROUPING SETS ((month),(method),()) ORDER BY month,method
    """), params)
    result.update(months=[], methods=[], total="0.00", count=0)
    for row in groups:
        amount = format(row.amount or 0, ".2f")
        if row.month:
            result["months"].append({"name": row.month, "amount": amount})
        elif row.method:
            result["methods"].append({"name": row.method, "amount": amount})
        else:
            result.update(total=amount, count=row.count)
    return {"code": 0, "data": result, "msg": ""}


@router.get("/paid-page")
def paid_page(request: Request, projectId: PROJECT = None, currency: CURRENCY = None,
              keyword: Annotated[str, Query(max_length=128)] = "",
              method: Annotated[str, Query(max_length=100)] = "", paidOn: date | None = None,
              pageNo: Annotated[int, Query(ge=1, le=10000000)] = 1, db: Session = Depends(database)):
    user = employee_access(request, db, "finance:paid:query")
    params, result = selection(db, user.id, projectId, currency)
    result["methods"] = db.scalars(text(SCOPE + "SELECT DISTINCT method" + SELECTION + " ORDER BY method"), params).all()
    params.update(keyword=keyword.strip(), method=method, day=paidOn, offset=(pageNo-1)*20)
    rows = db.execute(text(SCOPE + """, filtered AS (
        SELECT * """ + SELECTION + """
          AND (:method='' OR method=:method)
          AND (cast(:day AS date) IS NULL OR (paid_at AT TIME ZONE 'Asia/Shanghai')::date=:day)
          AND (:keyword='' OR strpos(lower(application_no),lower(:keyword))>0
                           OR strpos(lower(creator_name),lower(:keyword))>0)
    ), page AS (SELECT * FROM filtered ORDER BY paid_at DESC,id DESC LIMIT 20 OFFSET :offset)
    SELECT totals.total,p.id,p.application_no AS "applicationNo",p.creator_name AS "creatorName",
           u.nickname AS applicant,p.method,p.amount::text AS amount,p.paid_at AS "paidAt"
    FROM (SELECT count(*) AS total FROM filtered) totals LEFT JOIN page p ON true
    LEFT JOIN iam_user u ON u.id=p.applicant_id ORDER BY p.paid_at DESC,p.id DESC
    """), params).mappings().all()
    result.update(total=rows[0]["total"], list=[{k:v for k,v in row.items() if k!="total"}
                                                for row in rows if row["id"] is not None])
    return {"code": 0, "data": result, "msg": ""}
