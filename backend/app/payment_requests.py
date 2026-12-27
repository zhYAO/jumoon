"""Project payment lifecycle. A request lock serializes review, withdrawal and settlement."""
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from app.downloads import download_response
from app.finance import PAYMENT_PAGE_SIZE
from app.iam.auth import same_origin
from app.iam.permissions import authorized_employee, can_delete_payment, employee_access, has_permission
from app.iam.scope import visible_employees
from app.payment_forms import Action, FileData, NewPayment, PaymentFields, digest, valid_screenshot
from app.project_creators import project_names, require_project_members

router = APIRouter(prefix="/admin-api/finance/requests")
CREATE, REVIEW = "finance:request:create", "finance:request:review"
STATES = {"withdraw": ({"pending","approved"}, "withdrawn"), "resubmit": ({"withdrawn","returned"}, "pending"),
          "return": ({"pending"}, "returned"), "approve": ({"pending"}, "approved"), "pay": ({"approved"}, "paid")}
LABELS = {"delete":"删除付款单", "create":"提交付款申请", "withdraw":"撤回", "resubmit":"修改并重提", "return":"退回补充",
          "approve":"通过审核", "pay":"登记付款", "import":"导入付款明细表"}
COLUMNS = """r.id,r.application_no AS "applicationNo",r.project_id AS "projectId",p.name AS project,
    r.applicant_id AS "applicantId",u.nickname AS applicant,r.creator_name AS "creatorName",
    coalesce(r.payee_name,r.creator_name) AS "payeeName", r.cooperation_date AS "cooperationDate",
    r.cooperation_completed_date AS "cooperationCompletedDate",
    r.amount::text AS amount,r.currency,r.method,r.state,r.version,r.created_at AS "createdAt" """
DIRECTORY = " JOIN finance_project p ON p.id=r.project_id JOIN iam_user u ON u.id=r.applicant_id "
SOURCE = " FROM finance_request r" + DIRECTORY


@router.get("/page")
def page(request: Request, view: Literal["mine","queue","all"]="mine", projectId: Annotated[int|None,Query(gt=0)]=None,
         keyword: Annotated[str,Query(max_length=160)]="", state: str="", method: str="", currency: str="",
         pageNo: Annotated[int,Query(ge=1,le=10000000)]=1,
         pageSize: Annotated[int,Query(ge=1,le=100)]=PAYMENT_PAGE_SIZE, db: Session=Depends(database)):
    actor, info = authorized_employee(request, db, "finance:paid:query")
    params = {"uid": actor.id}
    if view=="queue" and not has_permission(info, REVIEW):
        raise HTTPException(403,"无权查看财务待办")
    conditions = ["r.deleted_at IS NULL"]
    if view=="mine":
        conditions.append("r.applicant_id=:uid")
    if view=="queue":
        conditions.append("r.state IN ('pending','approved')")
    for col,val in [("project_id",projectId),("state",state),("currency",currency)]:
        if val:
            conditions.append(f"r.{col}=:{col}")
            params[col]=val
    if method:
        conditions.append("r.method = ANY(string_to_array(:method, ','))")
        params["method"] = method
    if keyword.strip():
        conditions.append("strpos(lower(concat_ws(' ',r.application_no,r.creator_name,u.nickname)),lower(:q))>0")
        params["q"]=keyword.strip()
    params.update(size=pageSize, offset=(pageNo-1)*pageSize)
    where = " WHERE " + " AND ".join(conditions)
    if "q" in params:
        # Nickname search needs the user join. Evaluate it only once for count and page.
        filtered = "filtered AS (SELECT " + COLUMNS + SOURCE + where + "),"
        count_from = "FROM filtered"
        page_sql = "SELECT * FROM filtered ORDER BY id DESC LIMIT :size OFFSET :offset"
    else:
        # Both directory references are NOT NULL foreign keys. Page before joining,
        # keeping the count and rows on the same PostgreSQL snapshot.
        filtered = ""
        count_from = "FROM finance_request r" + where
        page_sql = ("SELECT " + COLUMNS + "FROM (SELECT r.* " + count_from +
                    " ORDER BY r.id DESC LIMIT :size OFFSET :offset) r" + DIRECTORY)
    rows=db.execute(text(f"""WITH {filtered} page AS ({page_sql})
        SELECT totals.total,page.*,
            (SELECT e.created_at FROM finance_request_event e WHERE e.request_id=page.id
             AND e.action='修改并重提' ORDER BY e.id DESC LIMIT 1) AS "resubmittedAt"
        FROM (SELECT count(*) AS total {count_from}) totals LEFT JOIN page ON true
        ORDER BY page.id DESC"""),params).mappings().all()
    projects=db.execute(text("SELECT id,name FROM finance_project WHERE deleted_at IS NULL ORDER BY name,id")).mappings().all()
    items = [dict(r) for r in rows if r.id is not None]
    for item in items:
        item.pop("total")
        item["canDelete"] = can_delete_payment(actor, info, item["applicantId"], item["state"])
    return {"code":0,"data":{"list":items,"total":rows[0].total,"projects":projects},"msg":""}


@router.get("/project-creators")
def creators(projectId: Annotated[int, Query(gt=0)], request: Request, db: Session = Depends(database)):
    # Operators can apply for payment without access to the project management directory.
    employee_access(request, db, CREATE)
    if not db.scalar(text("SELECT id FROM finance_project WHERE id=:pid AND deleted_at IS NULL"), {"pid": projectId}):
        raise HTTPException(404, "项目不存在或已删除")
    return {"code": 0, "data": project_names(db, projectId), "msg": ""}


@router.get("/{rid:int}")
def detail(rid:int,request:Request,db:Session=Depends(database)):
    employee_access(request, db, "finance:paid:query")
    row=db.execute(text("SELECT "+COLUMNS+""",r.country,r.urgent,r.cooperation_month AS "cooperationMonth",
        r.remark,r.payee_info,paid.paid_at AS "paidAt" """+SOURCE+
        "LEFT JOIN finance_paid_payment paid ON paid.application_no=r.application_no WHERE r.id=:id AND r.deleted_at IS NULL"),
        {"id":rid}).mappings().one_or_none()
    if row is None:
        raise HTTPException(404,"申请不存在或无权查看")
    row = dict(row)
    row["payeeInfo"]=row.pop("payee_info")
    row["hasPayeeInfo"]=bool(row["payeeInfo"])
    row["history"]=db.execute(text("""SELECT e.action,e.note,e.snapshot,e.created_at AS "createdAt",u.nickname AS actor
        FROM finance_request_event e JOIN iam_user u ON u.id=e.actor_id WHERE e.request_id=:id ORDER BY e.id"""),{"id":rid}).mappings().all()
    row["files"]=db.execute(text("SELECT purpose,filename AS name,media_type AS type FROM finance_request_file WHERE request_id=:id ORDER BY purpose"),{"id":rid}).mappings().all()
    return {"code":0,"data":row,"msg":""}


@router.get("/{rid:int}/file/{purpose}")
def download(rid:int,purpose:Literal["receipt","cooperation"],request:Request,db:Session=Depends(database),binary:bool=False):
    employee_access(request, db, "finance:paid:query")
    f=db.execute(text("""SELECT f.filename,f.media_type,f.content FROM finance_request_file f
                       JOIN finance_request r ON r.id=f.request_id
                       WHERE r.id=:id AND r.deleted_at IS NULL AND f.purpose=:purpose"""),{"id":rid,"purpose":purpose}).one_or_none()
    if not f:
        raise HTTPException(404,"附件不存在")
    return download_response(f.filename, f.media_type, f.content, binary=binary)


def store_file(db,rid,purpose,file: FileData | None):
    if file is not None:
        raw,mime=file.decoded
        db.execute(text("""INSERT INTO finance_request_file VALUES (:rid,:purpose,:name,:mime,:raw)
            ON CONFLICT(request_id,purpose) DO UPDATE SET filename=excluded.filename,media_type=excluded.media_type,content=excluded.content"""),
            {"rid":rid,"purpose":purpose,"name":file.name,"mime":mime,"raw":raw})


def payment_values(db, data: PaymentFields, rid: int | None = None):
    require_project_members(db, data.projectId, data.creatorName, data.payeeName)
    if data.attachment is None:
        # Older releases accepted PDFs and checked only the file signature.
        stored = db.execute(text("""
            SELECT f.content, f.media_type FROM finance_request r JOIN finance_request_file f ON f.request_id=r.id
            WHERE r.id=:rid AND r.project_id=:project AND r.creator_name=:creator
              AND f.purpose='cooperation' AND f.media_type IN ('image/png','image/jpeg')
        """), {"rid": rid, "project": data.projectId, "creator": data.creatorName}).one_or_none()
        if stored is None:
            raise HTTPException(422, "请上传达人合作截图后再提交")
        if not valid_screenshot(stored.content, stored.media_type):
            raise HTTPException(422, "原达人合作截图无法读取，请替换后重新提交")
    return data.model_dump(exclude={"attachment","requestId"})


INSERT_REQUEST = """INSERT INTO finance_request(application_no,project_id,applicant_id,creator_name,amount,
        currency,method,payee_info,country,urgent,cooperation_month,remark,state,
        payee_name,cooperation_date,cooperation_completed_date,created_at)
        VALUES (:number,:projectId,:applicant,:creatorName,:amount,:currency,:method,:payeeInfo,:country,:urgent,
                :cooperationMonth,:remark,:state,:payeeName,:cooperationDate,:cooperationCompletedDate,
                coalesce(:createdAt,now()))"""


def new_request(db,fields,applicant,number,state="pending"):
    return db.scalar(text(INSERT_REQUEST + " RETURNING id"),
                     {"cooperationMonth":"","createdAt":None,"number":number,"applicant":applicant,"state":state,**fields})


def previous_result(db,actor,key,fingerprint,rid=None):
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":f"{actor}/{key}"})
    existing=db.execute(text("SELECT digest,request_id FROM finance_request_event WHERE actor_id=:actor AND operation_key=:key"),
                        {"actor":actor,"key":key}).one_or_none()
    if existing and (existing.digest!=fingerprint or (rid is not None and rid!=existing.request_id)):
        raise HTTPException(409,"同一次操作的内容已改变")
    if existing and db.scalar(text("SELECT deleted_at FROM finance_request WHERE id=:id"), {"id":existing.request_id}):
        raise HTTPException(409, "该付款单已删除，请刷新列表")
    return existing.request_id if existing else None


SNAPSHOT = """jsonb_build_object(
    'project',p.name,'creatorName',r.creator_name,'amount',r.amount::text,'currency',r.currency,
    'method',r.method,'country',r.country,'urgent',r.urgent,'month',r.cooperation_month,'remark',r.remark,
    'payeeName',coalesce(r.payee_name,r.creator_name),'cooperationDate',r.cooperation_date,
    'cooperationCompletedDate',r.cooperation_completed_date)"""


def unrecorded_fields(db, rid):
    # Older Excel imports have no snapshot. Save only the last known values on
    # the new event, without rewriting the original event or storing bank details.
    return db.scalar(text(f"""
        SELECT jsonb_build_object('previous', {SNAPSHOT})::text
        FROM finance_request r JOIN finance_project p ON r.project_id=p.id
        WHERE r.id=:rid AND NOT EXISTS (
            SELECT FROM finance_request_event e WHERE e.request_id=r.id AND e.snapshot IS NOT NULL)
    """), {"rid":rid})


def record(db,rid,actor,action,key=None,fingerprint=None,note="",snapshot_extra=None):
    db.execute(text(f"""INSERT INTO finance_request_event(request_id,actor_id,action,note,operation_key,digest,snapshot)
        SELECT :rid,:actor,:action,:note,:key,:digest,CASE WHEN :revision THEN {SNAPSHOT} || CAST(:extra AS jsonb)
            END FROM finance_request r JOIN finance_project p ON r.project_id=p.id WHERE r.id=:rid"""),
        {"rid":rid,"actor":actor,"action":LABELS[action],"note":note,"extra":snapshot_extra or "{}",
         "revision":action in ("create","resubmit","import"),"key":key,"digest":fingerprint})


@router.post("/create",dependencies=[Depends(same_origin)])
def create(data:NewPayment,request:Request,db:Session=Depends(database)):
    actor=employee_access(request,db,CREATE)
    fingerprint=digest(data)
    rid=previous_result(db,actor.id,data.requestId,fingerprint)
    if rid is None:
        rid=new_request(db,payment_values(db,data),actor.id,"PR-"+uuid4().hex[:16].upper())
        store_file(db,rid,"cooperation",data.attachment)
        record(db,rid,actor.id,"create",data.requestId,fingerprint)
    db.commit()
    return {"code":0,"data":rid,"msg":""}


INSERT_PAID = """INSERT INTO finance_paid_payment(application_no,project_id,creator_name,applicant_id,
         recorded_by,currency,amount,method,paid_at) SELECT application_no,project_id,creator_name,applicant_id,
         :actor,currency,amount,method,:paid """


def settle(db,rid,actor,paid_at):
    db.execute(text(INSERT_PAID + "FROM finance_request WHERE id=:id"), {"id":rid,"actor":actor,"paid":paid_at})


@router.put("/{rid:int}/action",dependencies=[Depends(same_origin)])
def transition(rid:int,data:Action,request:Request,db:Session=Depends(database)):
    reviewing=data.action in ("return","approve","pay")
    actor,info=authorized_employee(request,db,REVIEW if reviewing else CREATE)
    fingerprint=digest(data)
    if previous_result(db,actor.id,data.requestId,fingerprint,rid):
        return {"code":0,"data":rid,"msg":""}
    row=db.execute(text("SELECT applicant_id,state,version FROM finance_request WHERE id=:id AND deleted_at IS NULL FOR UPDATE"),{"id":rid}).one_or_none()
    if row is None:
        raise HTTPException(404,"申请不存在或无权处理")
    if not reviewing and row.applicant_id != actor.id:
        # 共享财务待办只授予审核和登记，代为撤回仍须符合管理员的数据范围。
        manager = info["isSuperAdmin"] or "manager" in info["roles"]
        if data.action != "withdraw" or not manager or not db.scalar(text(
            visible_employees(operator_is_personal=True) + " SELECT EXISTS(SELECT 1 FROM visible_employee WHERE id=:applicant)"
        ), {"uid":actor.id,"applicant":row.applicant_id}):
            raise HTTPException(404,"申请不存在或无权处理")
    permitted,next_state=STATES[data.action]
    if row.version!=data.version or row.state not in permitted:
        raise HTTPException(409,"申请状态已变更，请刷新后核对")
    previous = None
    if data.payment:
        values=payment_values(db,data.payment,rid)
        previous = unrecorded_fields(db, rid)
        db.execute(text("""UPDATE finance_request SET project_id=:projectId,creator_name=:creatorName,amount=:amount,
            currency=:currency,method=:method,payee_info=:payeeInfo,country=:country,urgent=:urgent,
            payee_name=:payeeName,cooperation_date=:cooperationDate,cooperation_completed_date=:cooperationCompletedDate,
            cooperation_month=CASE WHEN project_id=:projectId AND creator_name=:creatorName AND CAST(:cooperationDate AS date) IS NULL
                              THEN cooperation_month ELSE '' END,
            remark=:remark WHERE id=:id"""),{**values,"id":rid})
        store_file(db,rid,"cooperation",data.payment.attachment)
    if data.action=="pay":
        settle(db,rid,actor.id,data.paidAt)
        store_file(db,rid,"receipt",data.receipt)
    db.execute(text("UPDATE finance_request SET state=:state,version=version+1 WHERE id=:id"),{"id":rid,"state":next_state})
    record(db,rid,actor.id,data.action,data.requestId,fingerprint,
           note=data.reason.strip() if data.action=="return" else "", snapshot_extra=previous)
    db.commit()
    return {"code":0,"data":rid,"msg":""}


@router.delete("/{rid:int}", dependencies=[Depends(same_origin)])
def delete_payment(rid: int, version: Annotated[int, Query(gt=0)], request: Request, db: Session = Depends(database)):
    actor, info = authorized_employee(request, db, "finance:paid:query")
    row = db.execute(text("""SELECT applicant_id,state,version FROM finance_request
                             WHERE id=:id AND deleted_at IS NULL FOR UPDATE"""), {"id": rid}).one_or_none()
    if row is None:
        raise HTTPException(404, "付款单不存在或已删除")
    if not can_delete_payment(actor, info, row.applicant_id, row.state):
        if row.state == "paid":
            raise HTTPException(403, "仅超级管理员可删除已付款单")
        raise HTTPException(403, "只能删除本人申请的付款单")
    if version != row.version:
        raise HTTPException(409, "付款单状态已变更，请刷新列表后重新确认")
    db.execute(text("""UPDATE finance_request SET deleted_at=now(), deleted_by=:actor, version=version+1
                       WHERE id=:id"""), {"id": rid, "actor": actor.id})
    record(db, rid, actor.id, "delete")
    db.commit()
    return {"code": 0, "data": True, "msg": ""}
