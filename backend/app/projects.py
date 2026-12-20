"""The staff project register shares its project identity with the payment ledger."""
from typing import Annotated
from unicodedata import normalize
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, StringConstraints
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from app.iam.auth import same_origin
from app.iam.permissions import authorized_employee, can_delete_business_record, employee_access
from app.project_creators import CreatorBatch, CreatorName, add_creators, project_names

router = APIRouter(prefix="/admin-api/project")

# Both the directory and the locked delete recheck use the same rule. Legacy ledger
# entries without a matching request still count, while a deleted request does not.
HAS_PAYMENTS = """
    EXISTS (SELECT FROM finance_request r WHERE r.project_id=p.id AND r.deleted_at IS NULL)
    OR EXISTS (SELECT FROM finance_paid_payment pay WHERE pay.project_id=p.id
        AND NOT EXISTS (SELECT FROM finance_request r
                        WHERE r.application_no=pay.application_no AND r.deleted_at IS NOT NULL))
"""


def project(row, actor, info):
    year = f"{row.year}-" if row.year else ""
    return {"canDelete": not row.creators and not row.has_payments and can_delete_business_record(actor, info, row.owner_id),
            "id": row.id, "name": row.name, "code": f"JM-{year}{row.id:04d}", "creators": row.creators}


@router.get("/page")
def page(request: Request, db: Session = Depends(database), name: Annotated[str, Query(max_length=160)] = "",
         pageNo: Annotated[int, Query(ge=1, le=10000000)] = 1, pageSize: Annotated[int, Query(ge=1, le=100)] = 10):
    actor, info = authorized_employee(request, db, "project:query")
    # Page projects before expanding their members. Matches never hide other members of the same project.
    rows = db.execute(text(f"""
        WITH filtered AS (
            SELECT id,name,owner_id,extract(year FROM created_at AT TIME ZONE 'Asia/Shanghai')::int AS year
            FROM finance_project p WHERE p.deleted_at IS NULL AND (
                :name='' OR strpos(lower(p.name),lower(:name))>0 OR EXISTS (
                    SELECT FROM finance_project_creator pc JOIN finance_creator c ON c.id=pc.creator_id
                    WHERE pc.project_id=p.id AND pc.removed_at IS NULL AND strpos(lower(c.name),lower(:name))>0
                )
            )
        ), page AS (SELECT * FROM filtered ORDER BY id DESC LIMIT :size OFFSET :offset)
        SELECT totals.total,p.*,({HAS_PAYMENTS}) AS has_payments,coalesce((
            SELECT jsonb_agg(jsonb_build_object('membershipId',pc.id,'name',c.name,'otherProjects',ARRAY(
                SELECT other.name FROM finance_project_creator link JOIN finance_project other ON other.id=link.project_id
                WHERE link.creator_id=c.id AND link.removed_at IS NULL AND other.deleted_at IS NULL AND other.id<>p.id
                ORDER BY other.name,other.id
            )) ORDER BY pc.id)
            FROM finance_project_creator pc JOIN finance_creator c ON c.id=pc.creator_id
            WHERE pc.project_id=p.id AND pc.removed_at IS NULL
        ),'[]') AS creators
        FROM (SELECT count(*) AS total FROM filtered) totals LEFT JOIN page p ON true
        ORDER BY p.id DESC
    """), {"name": normalize("NFC", name.strip()), "size": pageSize, "offset": (pageNo-1)*pageSize}).all()
    items = [project(r, actor, info) for r in rows if r.id is not None]
    return {"code": 0, "data": {"list": items, "total": rows[0].total}, "msg": ""}


@router.get("/creators")
def find_creators(request: Request, name: Annotated[str, Query(max_length=160)], db: Session = Depends(database)):
    employee_access(request, db, "project:create")
    rows = db.execute(text("""
        SELECT c.name, ARRAY(
            SELECT p.name FROM finance_project_creator pc JOIN finance_project p ON p.id=pc.project_id
            WHERE pc.creator_id=c.id AND pc.removed_at IS NULL AND p.deleted_at IS NULL ORDER BY p.name,p.id
        ) AS projects
        FROM finance_creator c WHERE strpos(lower(c.name),lower(:name))>0
        ORDER BY (c.name=:name) DESC,c.name LIMIT 10
    """), {"name": normalize("NFC", name.strip())}).mappings().all()
    return {"code": 0, "data": rows, "msg": ""}


class ProjectCreate(CreatorBatch):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    requestId: UUID
    creatorNames: list[CreatorName] = Field(default_factory=list)


@router.post("/create", dependencies=[Depends(same_origin)])
def create(data: ProjectCreate, request: Request, db: Session = Depends(database)):
    actor = employee_access(request, db, "project:create")
    params = {"owner": actor.id, "name": data.name, "key": data.requestId}
    # Serialize the short create transaction so simultaneous submissions cannot both claim a name.
    db.execute(text("LOCK TABLE finance_project IN SHARE ROW EXCLUSIVE MODE"))
    existing = db.execute(text("SELECT id,name,deleted_at FROM finance_project WHERE owner_id=:owner AND creation_key=:key"),
                          params).one_or_none()
    if existing is not None:
        if existing.deleted_at is not None:
            raise HTTPException(409, "该次创建的项目已删除，请重新新建项目")
        if existing.name != data.name or project_names(db, existing.id, initial=True) != data.creatorNames:
            raise HTTPException(409, "该次创建已保存其他项目资料，请刷新列表核对")
        uid = existing.id
    else:
        if db.scalar(text("SELECT EXISTS (SELECT 1 FROM finance_project WHERE deleted_at IS NULL AND btrim(name)=:name)"), params):
            raise HTTPException(409, "项目名称已存在，请使用其他名称")
        uid = db.scalar(text("""INSERT INTO finance_project(owner_id,name,creation_key)
                                VALUES (:owner,:name,:key) RETURNING id"""), params)
        if data.creatorNames:
            add_creators(db, uid, data.creatorNames, actor.id, initial=True)
    db.commit()
    return {"code": 0, "data": uid, "msg": ""}


def lock_project(db: Session, project_id: int):
    row = db.execute(text("SELECT owner_id FROM finance_project WHERE id=:id AND deleted_at IS NULL FOR UPDATE"),
                     {"id": project_id}).one_or_none()
    if row is None:
        raise HTTPException(404, "项目不存在或已删除")
    return row


@router.post("/{pid:int}/creators", dependencies=[Depends(same_origin)])
def attach(pid: int, data: CreatorBatch, request: Request, db: Session = Depends(database)):
    actor = employee_access(request, db, "project:create")
    lock_project(db, pid)
    count = add_creators(db, pid, data.creatorNames, actor.id)
    db.commit()
    return {"code": 0, "data": count, "msg": ""}


@router.delete("/{pid:int}/creators/{membership_id:int}", dependencies=[Depends(same_origin)])
def detach(pid: int, membership_id: int, request: Request, db: Session = Depends(database)):
    actor = employee_access(request, db, "project:create")
    lock_project(db, pid)
    # Target this membership only, so a stale dialog cannot undo a subsequent re-add.
    result = db.execute(text("""
        UPDATE finance_project_creator SET removed_by=:actor,removed_at=now()
        WHERE id=:id AND project_id=:pid AND removed_at IS NULL
    """), {"actor": actor.id, "pid": pid, "id": membership_id})
    if not result.rowcount:
        raise HTTPException(409, "达人已不在该项目中，请刷新列表")
    db.commit()
    return {"code": 0, "data": True, "msg": ""}


@router.delete("/delete", dependencies=[Depends(same_origin)])
def delete_project(id: Annotated[int, Query(gt=0)], request: Request, db: Session = Depends(database)):
    actor, info = authorized_employee(request, db, "project:query")
    row = lock_project(db, id)
    if not can_delete_business_record(actor, info, row.owner_id):
        raise HTTPException(403, "只能删除自己创建的项目")
    if db.scalar(text("SELECT EXISTS (SELECT FROM finance_project_creator WHERE project_id=:id AND removed_at IS NULL)"),
                 {"id": id}):
        raise HTTPException(409, "项目仍有关联达人，请先移出达人")
    if db.scalar(text(f"SELECT {HAS_PAYMENTS} FROM finance_project p WHERE p.id=:id"), {"id": id}):
        raise HTTPException(409, "项目仍有关联的付款单，无法删除")
    db.execute(text("UPDATE finance_project SET deleted_at=now(), deleted_by=:actor WHERE id=:id"),
               {"actor": actor.id, "id": id})
    db.commit()
    return {"code": 0, "data": True, "msg": ""}
