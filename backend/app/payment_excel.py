"""Read and write payment workbooks using the same grants and ledger as the UI."""
from base64 import b64decode, b64encode
import json
from collections import defaultdict
from hashlib import sha256
from threading import BoundedSemaphore
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, File, Form, UploadFile
from pydantic import ValidationError
from sqlalchemy import text

from app.db import open_database
from app.finance import PAID_KEYWORD_MATCH, PAID_KEYWORD_MAX_LENGTH, PROJECT, shanghai_day_bounds
from app.iam.auth import same_origin
from app.iam.permissions import authorized_employee, employee_access, has_permission
from app.payment_forms import PaymentFields
from app.payment_requests import REVIEW, SOURCE, LABELS, request_scope
from app.payment_workbook import SHANGHAI, STATES, MAX_ROWS, upload_sha256, rows_from_upload, workbook

router = APIRouter(prefix="/admin-api/finance/excel")
IMPORT = "finance:request:import"
EXPORT = "finance:request:export"


def response(value):
    return {"code":0,"data":value,"msg":""}


_excel_slot = BoundedSemaphore(1)
EXCEL_LIMITS = dict(max_body_size=16 * 1024 * 1024,
                    form_limits={"max_fields": 4, "max_files": 1, "max_part_size": 256 * 1024})


def excel_slot():
    return _excel_slot


@router.get("/template")
def template(request:Request):
    with excel_slot(), open_database(request) as db:
        employee_access(request,db,IMPORT)
        return workbook("付款明细表模板",[])


@router.get("/export")
def export(request:Request,view:Literal["mine","queue","all","paid"],projectId:PROJECT=None,currency:str="",
           state:str="",method:str="",keyword:Annotated[str,Query(max_length=160)]="",paidOn:date|None=None):
    with excel_slot(), open_database(request) as db:
        db.execute(text("SET LOCAL statement_timeout = '60s'"))
        return export_workbook(request, db, view, projectId, currency, state, method, keyword, paidOn)


def export_workbook(request, db, view, projectId, currency, state, method, keyword, paidOn):
    actor,info=authorized_employee(request,db,EXPORT,REVIEW)
    review=has_permission(info,REVIEW)
    if view=="queue" and not review:
        raise HTTPException(403,"无权导出财务待办")
    params={"uid":actor.id,"review":review}
    scope, conditions = request_scope(db, actor.id)
    if view=="mine":
        conditions.append("r.applicant_id=:uid")
    elif view=="queue":
        conditions.append("r.state IN ('approved','pending')")
    elif view=="paid":
        if len(keyword) > PAID_KEYWORD_MAX_LENGTH:
            raise HTTPException(422,f"搜索关键词最多 {PAID_KEYWORD_MAX_LENGTH} 个字符")
        conditions.append("r.state='paid'")
    # 单独获运营导出权时，仅导出自己经办的申请或付款。
    if not info["isSuperAdmin"] and not {"finance","manager"}.intersection(info["roles"]):
        conditions.append("(r.applicant_id=:uid OR paid.recorded_by=:uid)")
    for column,value in [("project_id",None if projectId=="all" else projectId),
                         ("currency","" if currency=="all" else currency),("state",state)]:
        if value:
            conditions.append(f"r.{column}=:{column}")
            params[column]=value
    if method:
        conditions.append("r.method = ANY(string_to_array(:method, ','))")
        params["method"] = method
    if paidOn:
        conditions.append("paid.paid_at >= :day_start AND paid.paid_at < :day_end")
        params["day_start"], params["day_end"] = shanghai_day_bounds(paidOn)
    keyword=keyword.strip()
    if keyword:
        conditions.append(PAID_KEYWORD_MATCH if view=="paid" else
            "strpos(lower(concat_ws(' ',r.application_no,r.creator_name,u.nickname)),lower(:keyword))>0")
        params["keyword"]=keyword
    sql = """SELECT r.application_no AS number,p.name AS project,u.email AS applicant,r.creator_name AS "creatorName",
        r.amount,r.currency,r.method,r.state,paid.paid_at AS "paidAt",r.payee_info AS "payeeInfo",r.country,
        r.urgent,r.cooperation_month AS month,r.remark""" + SOURCE + """
        LEFT JOIN finance_paid_payment paid ON paid.application_no=r.application_no """
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    rows=db.execute(text(scope+sql+where+" ORDER BY r.id DESC"),params).mappings()
    return workbook("付款明细表",({**r,"state":STATES[r.state],"urgent":"加急" if r.urgent else "正常"} for r in rows))


def value(fields,key):
    raw=fields.get(key)
    return "" if raw is None else str(raw).strip()


def imported_time(raw):
    if not raw:
        raise ValueError("已付款缺少付款完成时间")
    try:
        stamp=raw if isinstance(raw,datetime) else datetime.fromisoformat(str(raw))
    except ValueError:
        raise ValueError("付款完成时间格式无效")
    if stamp.tzinfo is None:
        stamp=stamp.replace(tzinfo=SHANGHAI)
    if stamp>datetime.now(SHANGHAI):
        raise ValueError("付款完成时间不能晚于现在")
    return stamp


def preview_paid_at(fields):
    raw = fields.get("paidAt")
    if raw is None or raw == "":
        return ""
    try:
        return imported_time(raw).astimezone(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return value(fields, "paidAt")


def validate(fields,project_ids,emails,nicknames):
    state={"待审核":"pending","已付款":"paid"}.get(value(fields,"state"))
    if not state:
        raise ValueError("仅支持待审核或已付款")
    project=project_ids.get(value(fields,"project"),[])
    if len(project)!=1:
        raise ValueError("项目名称不唯一" if project else "项目不存在")
    key=value(fields,"applicant").casefold()
    applicant=emails.get(key) or nicknames.get(key, set())
    if len(applicant)!=1:
        raise ValueError("原发起人不唯一，请填写邮箱" if applicant else "原发起人不存在")
    paid=imported_time(fields.get("paidAt")) if state=="paid" else None
    payee=value(fields,"payeeInfo")
    urgency=value(fields,"urgent")
    if urgency not in ("","正常","加急"):
        raise ValueError("请核对加急 / 正常")
    try:
        payment=PaymentFields(projectId=project[0],creatorName=value(fields,"creatorName"),method=value(fields,"method"),
            amount=value(fields,"amount"),currency=value(fields,"currency"),payeeInfo=payee or ("未记录" if paid else ""),
            urgent=urgency=="加急",cooperationMonth=value(fields,"month"),country=value(fields,"country"),remark=value(fields,"remark"))
    except ValidationError as error:
        names={"creatorName":"收款人","method":"付款方式","amount":"付款金额","currency":"币种","payeeInfo":"收款资料",
               "cooperationMonth":"合作月份","country":"红人国家","remark":"备注"}
        raise ValueError("请核对"+ "、".join(names.get(e["loc"][0],str(e["loc"][0])) for e in error.errors(include_input=False)))
    return {**payment.model_dump(),"payeeInfo":payee},next(iter(applicant)),state,paid


def process(db,actor,file,selected=None,expected_sha=None,expected_attribution=None):
    file_sha = upload_sha256(file)
    if selected is not None and file_sha != expected_sha:
        raise HTTPException(409, "文件内容已变化，请重新预览并校验")
    sheet,source=rows_from_upload(file)
    if selected is not None:
        db.execute(text("SET LOCAL statement_timeout = '60s'"))
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('finance excel import',0))"))
    project_ids=defaultdict(list)
    for pid,name in db.execute(text("SELECT id,name FROM finance_project")):
        project_ids[name].append(pid)
    emails, nicknames = defaultdict(set), defaultdict(set)
    for uid,email,nickname,deleted in db.execute(text("SELECT id,email,nickname,deleted_at FROM iam_user")):
        emails[email.casefold()].add(uid)
        if deleted is None:
            nicknames[nickname.casefold()].add(uid)
    # A digest per worksheet row lets confirm verify any subset without a preview cache.
    # 5000 SHA-256 digests fit in a single 214 KiB form field after encoding.
    attribution = bytearray(32 * (source[-1][0] - 1 if source else 0))
    conflict = "员工或项目匹配结果已变化，请重新预览并校验"
    if selected is not None:
        try:
            previous = b64decode(expected_attribution.removeprefix("v1."), validate=True)
        except ValueError:
            raise HTTPException(409, conflict)
        if not expected_attribution.startswith("v1.") or len(previous) != len(attribution):
            raise HTTPException(409, conflict)
    batch = []
    numbers=[value(fields,"number") for _,fields,_ in source]
    existing=set(db.scalars(text("SELECT application_no FROM finance_request WHERE application_no=ANY(:numbers)"),{"numbers":numbers}))
    output=[]
    for n,fields,formula in source:
        number=value(fields,"number")
        row={"sheet":sheet,"row":n,"number":number,"applicant":value(fields,"applicant"),
             "state":value(fields,"state"),"paidAt":preview_paid_at(fields)}
        try:
            if formula:
                raise ValueError("请将公式或错误单元格替换为实际值")
            if not number or len(number)>160:
                raise ValueError("申请编号为空或过长")
            if number in existing:
                row.update(outcome="skip",reason="申请编号已存在，保留原记录")
            else:
                fields, applicant, state, paid = validate(fields,project_ids,emails,nicknames)
                if selected is not None and n not in selected:
                    row.update(outcome="skip", reason="未在已确认的预览中")
                    output.append(row)
                    continue
                key = (n, number, fields["projectId"], applicant, state)
                offset = (n-2)*32
                attribution[offset:offset+32] = sha256(json.dumps(key).encode()).digest()
                existing.add(number)
                if selected is not None:
                    batch.append({**fields,"applicant":applicant,"number":number,"state":state,"paid":paid})
                row.update(outcome=state,reason="计入项目支出" if paid else "进入财务待办")
        except ValueError as error:
            row.update(outcome="error",reason=str(error))
        if selected is not None and n in selected and row["outcome"] != "skip":
            offset = (n-2)*32
            if previous[offset:offset+32] != attribution[offset:offset+32]:
                raise HTTPException(409, conflict)
        output.append(row)
    if selected is None:
        checksum = "v1." + b64encode(attribution).decode()
        return response({"rows":output, "fileSha256":file_sha, "attributionChecksum":checksum})
    if batch:
        insert_batch(db, batch, actor, file.filename)
    db.commit()
    return response(output)


def arrays(rows, *keys):
    return {key: [row[key] for row in rows] for key in keys}


def insert_batch(db, batch, actor, filename):
    inserted = db.execute(text("""INSERT INTO finance_request(application_no,project_id,applicant_id,
        creator_name,amount,currency,method,payee_info,country,urgent,cooperation_month,remark,state)
        SELECT * FROM unnest(CAST(:number AS text[]),CAST(:projectId AS bigint[]),CAST(:applicant AS bigint[]),
            CAST(:creatorName AS text[]),CAST(:amount AS numeric(18,2)[]),CAST(:currency AS text[]),
            CAST(:method AS text[]),CAST(:payeeInfo AS text[]),CAST(:country AS text[]),CAST(:urgent AS boolean[]),
            CAST(:cooperationMonth AS text[]),CAST(:remark AS text[]),CAST(:state AS text[]))
        RETURNING id, application_no"""), arrays(batch, "number","projectId","applicant","creatorName","amount",
            "currency","method","payeeInfo","country","urgent","cooperationMonth","remark","state"))
    id_by_no = {row.application_no: row.id for row in inserted}
    db.execute(text("""INSERT INTO finance_request_event(request_id,actor_id,action,note,snapshot)
        SELECT id,:actor,:action,:filename,NULL FROM unnest(CAST(:ids AS bigint[])) AS id"""),
        {"ids":[id_by_no[row["number"]] for row in batch],"actor":actor,"action":LABELS["import"],"filename":filename})
    paid = [row for row in batch if row["paid"] is not None]
    if paid:
        db.execute(text("""INSERT INTO finance_paid_payment(application_no,project_id,creator_name,applicant_id,
            recorded_by,currency,amount,method,paid_at)
            SELECT number,project,creator,applicant,:actor,currency,amount,method,paid FROM
            unnest(CAST(:number AS text[]),CAST(:projectId AS bigint[]),CAST(:creatorName AS text[]),
                   CAST(:applicant AS bigint[]),CAST(:currency AS text[]),CAST(:amount AS numeric(18,2)[]),
                   CAST(:method AS text[]),CAST(:paid AS timestamptz[]))
            AS t(number,project,creator,applicant,currency,amount,method,paid)"""),
            {**arrays(paid,"number","projectId","creatorName","applicant","currency","amount","method","paid"),"actor":actor})


def selected_rows(raw):
    try:
        rows = json.loads(raw)
    except (ValueError, RecursionError):
        rows = None
    if not isinstance(rows,list) or len(rows)>MAX_ROWS or any(type(n) is not int or n<=0 for n in rows):
        raise HTTPException(422, "请选择最多 5000 个有效正整数行号")
    return set(rows)


@router.post("/preview",dependencies=[Depends(same_origin)], **EXCEL_LIMITS)
def preview(request:Request, file:UploadFile=File(...)):
    with excel_slot(), open_database(request) as db:
        actor=employee_access(request,db,IMPORT)
        return process(db,actor.id,file)


@router.post("/confirm",dependencies=[Depends(same_origin)], **EXCEL_LIMITS)
def confirm(request:Request, file:UploadFile=File(...), rows:str=Form(...),
            fileSha256:str=Form(...), attributionChecksum:str=Form(...)):
    with excel_slot(), open_database(request) as db:
        actor=employee_access(request,db,IMPORT)
        return process(db,actor.id,file,selected_rows(rows),fileSha256,attributionChecksum)
