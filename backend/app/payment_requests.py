"""Project payment lifecycle. A request lock serializes review, withdrawal and settlement."""
from contextlib import ExitStack
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, UploadFile, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from app.finance import PAYMENT_PAGE_SIZE, SCOPE
from app.iam.auth import same_origin
from app.iam.permissions import authorized_employee, employee_access, has_permission
from app.iam.scope import has_all_payment_scope, visible_employees
from app.payment_forms import Action, NewPayment, PaymentFields, digest, parse_payload
from app.payment_files import UPLOAD_LIMITS, check_file_fields, file_download, inspect_file, reader_lifetime, store_file

router = APIRouter(prefix="/admin-api/finance/requests")
CREATE, REVIEW = "finance:request:create", "finance:request:review"
STATES = {"withdraw": ({"pending","approved"}, "withdrawn"), "resubmit": ({"withdrawn","returned"}, "pending"),
          "return": ({"pending"}, "returned"), "approve": ({"pending"}, "approved"), "pay": ({"approved"}, "paid")}
LABELS = {"create":"提交付款申请", "withdraw":"撤回", "resubmit":"修改并重提", "return":"退回补充",
          "approve":"通过审核", "pay":"登记付款", "import":"导入付款明细表"}
COLUMNS = """r.id,r.application_no AS "applicationNo",r.project_id AS "projectId",p.name AS project,
    r.applicant_id AS "applicantId",u.nickname AS applicant,r.creator_name AS "creatorName",
    r.amount::text AS amount,r.currency,r.method,r.state,r.version,r.created_at AS "createdAt" """
SOURCE = " FROM finance_request r JOIN finance_project p ON p.id=r.project_id JOIN iam_user u ON u.id=r.applicant_id "
VISIBLE = """(r.applicant_id=:uid OR
    (r.state='paid' AND EXISTS (SELECT 1 FROM visible_paid v WHERE v.application_no=r.application_no))
    OR (r.state<>'paid' AND (r.applicant_id IN (SELECT id FROM visible_employee)
        OR (:review AND r.state IN ('pending','approved'))
        OR EXISTS (SELECT 1 FROM finance_request_event e WHERE e.actor_id=:uid AND e.request_id=r.id))))"""


def request_scope(db, uid):
    return ("", []) if has_all_payment_scope(db, uid) else (SCOPE, [VISIBLE])


def reading_params(request, db):
    user,info = authorized_employee(request, db, "finance:paid:query", REVIEW)
    return {"uid":user.id,"review":has_permission(info,REVIEW)}


@router.get("/page")
def page(request: Request, view: Literal["mine","queue","all"]="mine", projectId: Annotated[int|None,Query(gt=0)]=None,
         keyword: Annotated[str,Query(max_length=160)]="", state: str="", method: str="", currency: str="",
         pageNo: Annotated[int,Query(ge=1,le=10000)]=1, includeProjects: bool=True, db: Session=Depends(database)):
    params = reading_params(request,db)
    if view=="queue" and not params["review"]:
        raise HTTPException(403,"无权查看财务待办")
    scope, conditions = "", []
    if view=="mine":
        conditions.append("r.applicant_id=:uid")
    elif view=="queue":
        conditions.append("r.state IN ('pending','approved')")
    else:
        scope, conditions = request_scope(db, params["uid"])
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
    params.update(size=PAYMENT_PAGE_SIZE, offset=(pageNo-1)*PAYMENT_PAGE_SIZE)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    prefix = scope + ", " if scope else "WITH "
    rows=db.execute(text(prefix+"filtered AS (SELECT "+COLUMNS+SOURCE+where+"""),
        page AS (SELECT * FROM filtered ORDER BY id DESC LIMIT :size OFFSET :offset)
        SELECT totals.total,page.* FROM (SELECT count(*) AS total FROM filtered) totals LEFT JOIN page ON true
        ORDER BY page.id DESC"""),params).mappings().all()
    projects=None
    if includeProjects:
        projects=db.execute(text("SELECT id,name FROM finance_project ORDER BY name,id")).mappings().all()
    return {"code":0,"data":{"list":[{k:v for k,v in r.items() if k!="total"} for r in rows if r.id is not None],
                            "total":rows[0].total,"projects":projects},"msg":""}


def visible_record(db, params, rid):
    scope, conditions = request_scope(db, params["uid"])
    conditions.append("r.id=:id")
    row=db.execute(text(scope+" SELECT "+COLUMNS+""",r.country,r.urgent,r.cooperation_month AS "cooperationMonth",
        r.remark,r.payee_info,paid.paid_at AS "paidAt" """+SOURCE+
        "LEFT JOIN finance_paid_payment paid ON paid.application_no=r.application_no WHERE "+" AND ".join(conditions)),
        {**params,"id":rid}).mappings().one_or_none()
    if row is None:
        raise HTTPException(404,"申请不存在或无权查看")
    return row


@router.get("/{rid:int}")
def detail(rid:int,request:Request,db:Session=Depends(database)):
    params=reading_params(request,db)
    row=dict(visible_record(db,params,rid))
    row["payeeInfo"]=row.pop("payee_info")
    row["hasPayeeInfo"]=bool(row["payeeInfo"])
    row["history"]=db.execute(text("""SELECT e.action,e.note,e.snapshot,e.created_at AS "createdAt",u.nickname AS actor
        FROM finance_request_event e JOIN iam_user u ON u.id=e.actor_id WHERE e.request_id=:id ORDER BY e.id"""),{"id":rid}).mappings().all()
    row["files"]=db.execute(text("SELECT rf.purpose,f.filename AS name FROM finance_request_file rf JOIN finance_file f ON f.id=rf.file_id WHERE rf.request_id=:id ORDER BY rf.purpose"),{"id":rid}).mappings().all()
    return {"code":0,"data":row,"msg":""}


@router.get("/{rid:int}/file/{purpose}")
def download(rid:int,purpose:Literal["receipt","cooperation"],request:Request,db:Session=Depends(database, scope="function"),
             lifetime:ExitStack=Depends(reader_lifetime, scope="request")):
    visible_record(db, reading_params(request, db), rid)
    file = db.execute(text("""SELECT f.id, f.filename, f.media_type, f.size_bytes,
        (SELECT count(*) FROM finance_file_chunk WHERE file_id=f.id) AS chunk_count
        FROM finance_request_file rf JOIN finance_file f ON rf.file_id=f.id
        WHERE rf.request_id=:id AND rf.purpose=:purpose FOR SHARE OF f"""),
        {"id": rid, "purpose": purpose}).one_or_none()
    if file is None:
        raise HTTPException(404, "附件不存在")
    return file_download(request, file, lifetime)


def payment_values(db,data:PaymentFields):
    if not db.scalar(text("SELECT id FROM finance_project WHERE id=:id FOR KEY SHARE"),{"id":data.projectId}):
        raise HTTPException(422,"项目不存在")
    return data.model_dump(exclude={"requestId"})


def new_request(db,fields,applicant,number,state="pending"):
    return db.scalar(text("""INSERT INTO finance_request(application_no,project_id,applicant_id,creator_name,amount,
        currency,method,payee_info,country,urgent,cooperation_month,remark,state)
        VALUES (:number,:projectId,:applicant,:creatorName,:amount,:currency,:method,:payeeInfo,:country,:urgent,:cooperationMonth,:remark,:state)
        RETURNING id"""),{**fields,"number":number,"applicant":applicant,"state":state})


def previous_result(db,actor,key,fingerprint,rid=None):
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),{"key":f"{actor}/{key}"})
    existing=db.execute(text("SELECT digest,request_id FROM finance_request_event WHERE actor_id=:actor AND operation_key=:key"),
                        {"actor":actor,"key":key}).one_or_none()
    if existing and (existing.digest!=fingerprint or (rid is not None and rid!=existing.request_id)):
        raise HTTPException(409,"同一次操作的内容已改变")
    return existing.request_id if existing else None


def record(db,rid,actor,action,key=None,fingerprint=None,note=""):
    db.execute(text("""INSERT INTO finance_request_event(request_id,actor_id,action,note,operation_key,digest,snapshot)
        SELECT :rid,:actor,:action,:note,:key,:digest,CASE WHEN :revision THEN jsonb_build_object(
            'project',p.name,'creatorName',r.creator_name,'amount',r.amount::text,'currency',r.currency,
            'method',r.method,'country',r.country,'urgent',r.urgent,'month',r.cooperation_month,'remark',r.remark)
            END FROM finance_request r JOIN finance_project p ON r.project_id=p.id WHERE r.id=:rid"""),
        {"rid":rid,"actor":actor,"action":LABELS[action],"note":note,"revision":action in ("create","resubmit"),"key":key,"digest":fingerprint})


@router.post("/create",dependencies=[Depends(same_origin), Depends(check_file_fields)], **UPLOAD_LIMITS)
def create(request:Request, payload:str=Form(...), attachment:UploadFile | None=File(None), db:Session=Depends(database)):
    data = parse_payload(NewPayment, payload)
    actor=employee_access(request,db,CREATE)
    meta = inspect_file(attachment, "达人合作截图")
    fingerprint=digest(data, meta)
    rid=previous_result(db,actor.id,data.requestId,fingerprint)
    if rid is None:
        rid=new_request(db,payment_values(db,data),actor.id,"PR-"+uuid4().hex[:16].upper())
        store_file(db,rid,"cooperation",attachment, meta)
        record(db,rid,actor.id,"create",data.requestId,fingerprint)
    db.commit()
    return {"code":0,"data":rid,"msg":""}


def settle(db,rid,actor,paid_at):
    db.execute(text("""INSERT INTO finance_paid_payment(application_no,project_id,creator_name,applicant_id,
         recorded_by,currency,amount,method,paid_at) SELECT application_no,project_id,creator_name,applicant_id,
         :actor,currency,amount,method,:paid FROM finance_request WHERE id=:id"""),{"id":rid,"actor":actor,"paid":paid_at})


@router.put("/{rid:int}/action",dependencies=[Depends(same_origin), Depends(check_file_fields)], **UPLOAD_LIMITS)
def transition(rid:int, request:Request, payload:str=Form(...), attachment:UploadFile | None=File(None),
               receipt:UploadFile | None=File(None), db:Session=Depends(database)):
    data = parse_payload(Action, payload)
    reviewing=data.action in ("return","approve","pay")
    actor,info=authorized_employee(request,db,REVIEW if reviewing else CREATE)
    if attachment is not None and data.action != "resubmit":
        raise HTTPException(422, "仅修改并重提时可上传达人合作截图")
    if receipt is not None and data.action != "pay":
        raise HTTPException(422, "仅登记付款时可上传付款凭证")
    meta = inspect_file(receipt, "付款凭证") if receipt else inspect_file(attachment, "达人合作截图")
    fingerprint=digest(data, meta)
    if previous_result(db,actor.id,data.requestId,fingerprint,rid):
        return {"code":0,"data":rid,"msg":""}
    row=db.execute(text("SELECT applicant_id,state,version FROM finance_request WHERE id=:id FOR UPDATE"),{"id":rid}).one_or_none()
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
    if data.payment:
        values=payment_values(db,data.payment)
        db.execute(text("""UPDATE finance_request SET project_id=:projectId,creator_name=:creatorName,amount=:amount,
            currency=:currency,method=:method,payee_info=:payeeInfo,country=:country,urgent=:urgent,
            cooperation_month=:cooperationMonth,remark=:remark WHERE id=:id"""),{**values,"id":rid})
        store_file(db,rid,"cooperation",attachment, meta)
    if data.action=="pay":
        settle(db,rid,actor.id,data.paidAt)
        store_file(db,rid,"receipt",receipt, meta)
    db.execute(text("UPDATE finance_request SET state=:state,version=version+1 WHERE id=:id"),{"id":rid,"state":next_state})
    record(db,rid,actor.id,data.action,data.requestId,fingerprint,data.reason.strip() if data.action=="return" else "")
    db.commit()
    return {"code":0,"data":rid,"msg":""}
