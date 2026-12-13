"""The staff project register shares its project identity with the payment ledger."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from app.iam.auth import same_origin
from app.iam.permissions import authorized_employee, can_delete_business_record, employee_access

router = APIRouter(prefix="/admin-api/project")


def project(row, actor, info):
    year = f"{row.year}-" if row.year else ""
    return {"canDelete": can_delete_business_record(actor, info, row.owner_id),
            "id": row.id, "name": row.name, "code": f"JM-{year}{row.id:04d}"}


@router.get("/page")
def page(request: Request, db: Session = Depends(database), name: Annotated[str, Query(max_length=160)] = "",
         pageNo: Annotated[int, Query(ge=1, le=10000000)] = 1, pageSize: Annotated[int, Query(ge=1, le=100)] = 20):
    actor, info = authorized_employee(request, db, "project:query")
    rows = db.execute(text("""WITH filtered AS (
        SELECT id,name,owner_id,extract(year FROM created_at AT TIME ZONE 'Asia/Shanghai')::int AS year FROM finance_project
        WHERE deleted_at IS NULL AND strpos(lower(name),lower(:name))>0
    ), page AS (SELECT * FROM filtered ORDER BY id DESC LIMIT :size OFFSET :offset)
    SELECT totals.total,p.* FROM (SELECT count(*) AS total FROM filtered) totals LEFT JOIN page p ON true
    ORDER BY p.id DESC"""), {"name":name.strip(),"size":pageSize,"offset":(pageNo-1)*pageSize}).all()
    return {"code":0,"data":{"list":[project(r, actor, info) for r in rows if r.id is not None],"total":rows[0].total},"msg":""}


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    requestId: UUID


@router.post("/create", dependencies=[Depends(same_origin)])
def create(data: ProjectCreate, request: Request, db: Session = Depends(database)):
    actor = employee_access(request, db, "project:create")
    params = {"owner":actor.id,"name":data.name,"key":data.requestId}
    # Serialize the short create transaction so simultaneous submissions cannot both claim a name.
    db.execute(text("LOCK TABLE finance_project IN SHARE ROW EXCLUSIVE MODE"))
    existing = db.execute(text("SELECT id,name,deleted_at FROM finance_project WHERE owner_id=:owner AND creation_key=:key"),
                          params).one_or_none()
    if existing is not None:
        if existing.deleted_at is not None:
            raise HTTPException(409, "该次创建的项目已删除，请重新新建项目")
        if existing.name != data.name:
            raise HTTPException(409, "该次创建已保存为其他项目名称，请刷新列表核对")
        uid = existing.id
    else:
        if db.scalar(text("SELECT EXISTS (SELECT 1 FROM finance_project WHERE deleted_at IS NULL AND btrim(name)=:name)"), params):
            raise HTTPException(409, "项目名称已存在，请使用其他名称")
        uid = db.scalar(text("""INSERT INTO finance_project(owner_id,name,creation_key)
                                VALUES (:owner,:name,:key) RETURNING id"""), params)
    db.commit()
    return {"code":0,"data":uid,"msg":""}


@router.delete("/delete", dependencies=[Depends(same_origin)])
def delete_project(id: Annotated[int, Query(gt=0)], request: Request, db: Session = Depends(database)):
    actor, info = authorized_employee(request, db, "project:query")
    # A create, resubmission or workbook import holds KEY SHARE until it commits.
    row = db.execute(text("SELECT owner_id,deleted_at FROM finance_project WHERE id=:id FOR UPDATE"),
                     {"id": id}).one_or_none()
    if row is None or row.deleted_at is not None:
        raise HTTPException(404, "项目不存在或已删除")
    if not can_delete_business_record(actor, info, row.owner_id):
        raise HTTPException(403, "只能删除自己创建的项目")
    if db.scalar(text("""
        SELECT EXISTS (SELECT FROM finance_request WHERE project_id=:id AND deleted_at IS NULL)
            OR EXISTS (SELECT FROM finance_paid_payment p WHERE p.project_id=:id
                       AND NOT EXISTS (SELECT FROM finance_request r
                                       WHERE r.application_no=p.application_no AND r.deleted_at IS NOT NULL))
    """), {"id": id}):
        raise HTTPException(409, "项目仍有关联的付款单，无法删除")
    db.execute(text("UPDATE finance_project SET deleted_at=now(), deleted_by=:actor WHERE id=:id"),
               {"actor": actor.id, "id": id})
    db.commit()
    return {"code": 0, "data": True, "msg": ""}
