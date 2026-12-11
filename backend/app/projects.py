"""The staff project register shares its project identity with the payment ledger."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from app.iam.auth import same_origin
from app.iam.scope import visible_employees
from app.iam.permissions import employee_access

router = APIRouter(prefix="/admin-api/project")
VISIBLE_PROJECTS = visible_employees(include_self=True) + """, projects AS (
    SELECT p.* FROM finance_project p JOIN visible_employee u ON u.id=p.owner_id
)"""


def project(row):
    year = f"{row.year}-" if row.year else ""
    return {"id": row.id, "name": row.name, "code": f"JM-{year}{row.id:04d}"}


@router.get("/page")
def page(request: Request, db: Session = Depends(database), name: Annotated[str, Query(max_length=160)] = "",
         pageNo: Annotated[int, Query(ge=1, le=10000)] = 1, pageSize: Annotated[int, Query(ge=1, le=100)] = 20):
    actor = employee_access(request, db, "project:query")
    rows = db.execute(text(VISIBLE_PROJECTS + """, filtered AS (
        SELECT id,name,extract(year FROM created_at AT TIME ZONE 'Asia/Shanghai')::int AS year FROM projects
        WHERE strpos(lower(name),lower(:name))>0
    ), page AS (SELECT * FROM filtered ORDER BY id DESC LIMIT :size OFFSET :offset)
    SELECT totals.total,p.* FROM (SELECT count(*) AS total FROM filtered) totals LEFT JOIN page p ON true
    ORDER BY p.id DESC"""), {"uid":actor.id,"name":name.strip(),"size":pageSize,"offset":(pageNo-1)*pageSize}).all()
    return {"code":0,"data":{"list":[project(r) for r in rows if r.id is not None],"total":rows[0].total},"msg":""}


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    requestId: UUID

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value):
        # Python also strips U+001C..U+001F, unlike Pydantic's string constraint.
        return value.strip() if isinstance(value, str) else value


@router.post("/create", dependencies=[Depends(same_origin)])
def create(data: ProjectCreate, request: Request, db: Session = Depends(database)):
    actor = employee_access(request, db, "project:create")
    params = {"owner":actor.id,"name":data.name,"key":data.requestId}
    retry_query = text("SELECT id,name FROM finance_project WHERE owner_id=:owner AND creation_key=:key")
    existing = db.execute(retry_query, params).one_or_none()
    if existing is None:
        uid = db.scalar(text("""INSERT INTO finance_project(owner_id,name,creation_key)
                                VALUES (:owner,:name,:key) ON CONFLICT DO NOTHING RETURNING id"""), params)
        if uid is None:
            existing = db.execute(retry_query, params).one_or_none()
            if existing is None:
                raise HTTPException(409, "项目名称已存在，请使用其他名称")
    if existing is not None:
        if existing.name != data.name:
            raise HTTPException(409, "该次创建已保存为其他项目名称，请刷新列表核对")
        uid = existing.id
    db.commit()
    return {"code":0,"data":uid,"msg":""}
