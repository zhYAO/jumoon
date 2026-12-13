"""Read and write payment workbooks using the same grants and ledger as the UI."""
from collections import defaultdict
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from app.finance import PAID_KEYWORD_MATCH, PAID_KEYWORD_MAX_LENGTH, PROJECT, SCOPE
from app.iam.auth import same_origin
from app.iam.permissions import authorized_employee, employee_access, has_permission
from app.payment_forms import PaymentFields
from app.payment_requests import REVIEW, SOURCE, new_request, record, settle
from app.payment_workbook import SHANGHAI, STATES, WorkbookFile, rows_from_upload, workbook

router = APIRouter(prefix="/admin-api/finance/excel")
IMPORT = "finance:request:import"
EXPORT = "finance:request:export"
# Export retains its own data scope even when the payment list is shared.
EXPORT_VISIBLE = """(r.applicant_id=:uid OR
    (r.state='paid' AND EXISTS (SELECT 1 FROM visible_paid v WHERE v.application_no=r.application_no))
    OR (r.state<>'paid' AND (r.applicant_id IN (SELECT id FROM visible_employee)
        OR (:review AND r.state IN ('pending','approved'))
        OR EXISTS (SELECT 1 FROM finance_request_event e WHERE e.actor_id=:uid AND e.request_id=r.id))))"""


def response(value):
    return {"code":0,"data":value,"msg":""}


@router.get("/template")
def template(request:Request,db:Session=Depends(database)):
    employee_access(request,db,IMPORT)
    return response(workbook("付款明细表模板",[]))


@router.get("/export")
def export(request:Request,view:Literal["mine","queue","all","paid"],projectId:PROJECT=None,currency:str="",
           state:str="",method:str="",keyword:Annotated[str,Query(max_length=160)]="",paidOn:date|None=None,
           db:Session=Depends(database)):
    actor,info=authorized_employee(request,db,EXPORT)
    review=has_permission(info,REVIEW)
    if view=="queue" and not review:
        raise HTTPException(403,"无权导出财务待办")
    params={"uid":actor.id,"review":review}
    conditions=["r.deleted_at IS NULL", EXPORT_VISIBLE]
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
        conditions.append("(paid.paid_at AT TIME ZONE 'Asia/Shanghai')::date=:day")
        params["day"]=paidOn
    keyword=keyword.strip()
    if keyword:
        conditions.append(PAID_KEYWORD_MATCH if view=="paid" else
            "strpos(lower(concat_ws(' ',r.application_no,r.creator_name,u.nickname)),lower(:keyword))>0")
        params["keyword"]=keyword
    sql = """SELECT r.application_no AS number,p.name AS project,u.email AS applicant,r.creator_name AS "creatorName",
        r.amount,r.currency,r.method,r.state,paid.paid_at AS "paidAt",r.payee_info AS "payeeInfo",r.country,
        r.urgent,r.cooperation_month AS month,r.remark""" + SOURCE + """
        LEFT JOIN finance_paid_payment paid ON paid.application_no=r.application_no WHERE """
    rows=db.execute(text(SCOPE+sql+" AND ".join(conditions)+" ORDER BY r.id DESC"),params).mappings()
    return response(workbook("付款明细表",({**r,"state":STATES[r.state],"urgent":"加急" if r.urgent else "正常"} for r in rows)))


class ConfirmFile(WorkbookFile):
    rows: list[int] = Field(max_length=5000)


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


def validate(fields,project_ids,employees):
    state={"待审核":"pending","已付款":"paid"}.get(value(fields,"state"))
    if not state:
        raise ValueError("仅支持待审核或已付款")
    project=project_ids.get(value(fields,"project"),[])
    if len(project)!=1:
        raise ValueError("项目名称不唯一" if project else "项目不存在")
    applicant=employees.get(value(fields,"applicant").casefold(),set())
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
    return {**payment.model_dump(exclude={"attachment"}),"payeeInfo":payee},next(iter(applicant)),state,paid


def process(db,actor,file,selected=None):
    sheet,source=rows_from_upload(file)
    project_ids=defaultdict(list)
    # Confirmation must serialize against project deletion, just like form submission.
    projects = "SELECT id,name FROM finance_project WHERE deleted_at IS NULL"
    if selected is not None:
        projects += " ORDER BY id FOR KEY SHARE"
    for pid,name in db.execute(text(projects)):
        project_ids[name].append(pid)
    employees=defaultdict(set)
    for uid,email,nickname in db.execute(text("SELECT id,email,nickname FROM iam_user")):
        employees[email.casefold()].add(uid)
        employees[nickname.casefold()].add(uid)
    if selected is not None:
        # 同时导入同一申请编号时，由第一笔提交占用该编号。
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('finance excel import',0))"))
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
                fields,applicant,state,paid=validate(fields,project_ids,employees)
                if selected is not None and n not in selected:
                    row.update(outcome="skip",reason="未在已确认的预览中")
                else:
                    existing.add(number)
                    if selected is not None:
                        rid=new_request(db,fields,applicant,number,state)
                        record(db,rid,actor,"import",note=file.name)
                        if paid:
                            settle(db,rid,actor,paid)
                    row.update(outcome=state,reason="计入项目支出" if paid else "进入财务待办")
        except ValueError as error:
            row.update(outcome="error",reason=str(error))
        output.append(row)
    if selected is not None:
        db.commit()
    return response(output)


@router.post("/preview",dependencies=[Depends(same_origin)])
def preview(file:WorkbookFile,request:Request,db:Session=Depends(database)):
    actor=employee_access(request,db,IMPORT)
    return process(db,actor.id,file)


@router.post("/confirm",dependencies=[Depends(same_origin)])
def confirm(file:ConfirmFile,request:Request,db:Session=Depends(database)):
    actor=employee_access(request,db,IMPORT)
    return process(db,actor.id,file,set(file.rows))
