"""Read and write payment workbooks using the same grants and ledger as the UI."""
import json
import os
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pydantic import Field, PositiveInt
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import database
from app.finance import PAID_KEYWORD_MATCH, PAID_KEYWORD_MAX_LENGTH, PROJECT, SCOPE
from app.iam.auth import same_origin
from app.iam.permissions import authorized_employee, employee_access, has_permission
from app.payment_import import DESTINATION, matching_numbers, preview_row, validate, value
from app.payment_matches import CreatorChoice, ImportCreators, ImportDirectory, project_members
from app.payment_requests import REVIEW, SOURCE, new_request, record, settle
from app.payment_workbook import SHEET_NAME, WorkbookFile, rows_from_upload, workbook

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


def export_row(row):
    """Only link to the authenticated detail page, never to a public file or a session URL."""
    original = row["source"] or {}
    stage = {"pending": "审批", "approved": "付款", "returned": "补充资料"}.get(row["state"])
    handler = row["applicant"] if row["state"] == "returned" else None
    completed = row["paidAt"]
    if row["state"] in ("withdrawn", "returned"):
        completed = row["lastActionAt"]
    if row["version"] == 1:
        if original.get("completedAt") and not completed:
            completed = datetime.fromisoformat(original["completedAt"])
        stage = original.get("stage") or stage
        handler = original.get("handler") or handler
    info = row["payeeInfo"]
    if row["payeeName"] != row["creatorName"] or info.startswith("收款人："):
        info = f"收款人：{row['payeeName']}\n{info}"
    return {
        **row, "payeeInfo": info, "completedAt": completed,
        "stage": stage, "handler": handler, "receipt": "1 个附件" if row["receipt"] else None,
        "cooperation": "1 个附件" if row["cooperation"] else None,
        "detailUrl": f"{os.environ['APP_ORIGIN']}/finance/payments?view=all&paymentId={row['id']}",
    }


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
    sql = """SELECT r.id, r.version, r.created_at AS "createdAt", p.name AS project,
        CASE WHEN EXISTS (SELECT 1 FROM iam_user x WHERE x.id<>u.id
            AND (lower(x.nickname)=lower(u.nickname) OR lower(x.email)=lower(u.nickname)))
            THEN u.email ELSE u.nickname END AS applicant, r.creator_name AS "creatorName",
        r.amount,r.currency,r.method,r.state,paid.paid_at AS "paidAt",r.payee_info AS "payeeInfo",r.country,
        r.urgent,r.remark,coalesce(r.payee_name,r.creator_name) AS "payeeName",
        EXISTS (SELECT FROM finance_request_file f WHERE f.request_id=r.id AND purpose='cooperation') AS cooperation,
        EXISTS (SELECT FROM finance_request_file f WHERE f.request_id=r.id AND purpose='receipt') AS receipt,
        (SELECT e.snapshot->'workbook' FROM finance_request_event e WHERE e.request_id=r.id
            AND e.action='导入付款明细表' ORDER BY e.id LIMIT 1) AS source,
        (SELECT e.created_at FROM finance_request_event e WHERE e.request_id=r.id
            AND e.action IN ('撤回','退回补充') ORDER BY e.id DESC LIMIT 1) AS "lastActionAt" """ + SOURCE + """
        LEFT JOIN finance_paid_payment paid ON paid.application_no=r.application_no WHERE """
    rows=db.execute(text(SCOPE+sql+" AND ".join(conditions)+" ORDER BY r.id DESC"),params).mappings()
    return response(workbook("付款明细表", (export_row(row) for row in rows)))


class ImportFile(WorkbookFile):
    projects: dict[str, PositiveInt] = Field(default_factory=dict, max_length=5000)
    employees: dict[str, PositiveInt] = Field(default_factory=dict, max_length=5000)
    creators: list[CreatorChoice] = Field(default_factory=list, max_length=5000)


class ConfirmFile(ImportFile):
    rows: list[int] = Field(max_length=5000)


@router.get("/mapping-options")
def mapping_options(request: Request, db: Session = Depends(database)):
    employee_access(request, db, IMPORT)
    # Only supply the name and ID needed by the picker. Disambiguate duplicate names.
    def options(table, name, condition=""):
        rows = db.execute(text(f"""
            SELECT id, {name} AS label, count(*) OVER (PARTITION BY lower({name})) AS matches
            FROM {table} WHERE deleted_at IS NULL {condition} ORDER BY {name}, id
        """))
        return [{"value": r.id, "label": r.label if r.matches == 1 else f"{r.label} (ID {r.id})"} for r in rows]
    return response({"projects": options("finance_project", "name"),
                     "employees": options("iam_user", "nickname", "AND enabled")})


@router.post("/creator-options", dependencies=[Depends(same_origin)])
def creator_options(project_ids: Annotated[list[PositiveInt], Body(min_length=1, max_length=5000)],
                    request: Request, db: Session = Depends(database)):
    _, info = authorized_employee(request, db, IMPORT)
    choices = {}
    for pid, mid, name in project_members(db, set(project_ids)):
        choices.setdefault(pid, []).append({"value": mid, "label": name})
    return response({"projects": choices, "canAdd": has_permission(info, "project:create")})


def process(db, actor, file, selected=None, *, can_add=False):
    if not can_add and any(c.target == "add" for c in file.creators):
        raise HTTPException(403, "没有为项目添加达人的权限，请选择项目内已有达人")
    sheet, source = rows_from_upload(file)
    current = sheet == SHEET_NAME
    directory = ImportDirectory(db, actor, sheet, file, selected is not None)
    output = []
    candidates = {}
    for n, fields, formula in source:
        row = preview_row(sheet, n, fields, current)
        output.append(row)
        row["project"] = value(fields, "project")
        try:
            if formula:
                raise ValueError("请将公式或错误单元格替换为实际值")
            if not current and (not row["number"] or len(row["number"]) > 160):
                raise ValueError("旧表编号为空或过长")
            pid = directory.resolve(row, "project")
            uid = directory.resolve(row, "applicant")
            problems = []
            if not pid:
                problems.append("项目名称不唯一" if directory.projects.get(row["project"]) else "项目不存在")
            if not uid:
                problems.append("发起人不唯一，请填写邮箱" if directory.employees.get(row["applicant"].casefold()) else "发起人不存在")
            if problems:
                raise ValueError("、".join(problems) if current else problems[0])
            candidates[n] = validate(fields, pid, uid, current)
        except ValueError as error:
            row.update(outcome="error", reason=str(error))

    numbers = [item.number for item in candidates.values()] if current else [r["number"] for r in output]
    existing = set(db.scalars(text("SELECT application_no FROM finance_request WHERE application_no=ANY(:numbers)"),
                              {"numbers": numbers}))
    matching = matching_numbers(db, candidates.values()) if current else set()
    creators = ImportCreators(db, directory, {item.fields["projectId"] for item in candidates.values()})
    for row, (_, fields, _) in zip(output, source, strict=True):
        n = row["row"]
        item = candidates.get(n)
        number = item.number if item else row["number"]
        if number in existing or (item and item.signature in matching):
            row.update(outcome="skip", reason="付款记录已存在")
            row.pop("unmatchedProject", None)
            row.pop("unmatchedApplicant", None)
        elif item is not None:
            # The original 14-column template only has a payee. Separate historical
            # payees remain exempt, but every explicit creator must match its project.
            if current or value(fields, "creatorName"):
                if not creators.resolve(row, item):
                    continue
                if current and item.signature in matching:
                    row.update(outcome="skip", reason="匹配后的付款记录已存在")
                    continue
            if selected is not None and n not in selected:
                row.pop("willAddCreator", None)
                row.update(outcome="skip", reason="未在已确认的预览中")
                continue
            existing.add(number)
            if current:
                matching.add(item.signature)
            if selected is not None:
                rid = new_request(db, item.fields, item.applicant, number, item.state)
                metadata = json.dumps({"workbook": item.metadata}) if item.metadata else None
                record(db, rid, actor, "import", note=file.name, snapshot_extra=metadata)
                if item.paid:
                    settle(db, rid, actor, item.paid)
                directory.remember(fields)
                creators.remember(row)
            row.update(outcome=item.state, reason=DESTINATION[item.state])
    if selected is not None:
        creators.save(db)
        directory.save(db)
        db.commit()
    return response(output)


@router.post("/preview", dependencies=[Depends(same_origin)])
def preview(file: ImportFile, request: Request, db: Session = Depends(database)):
    actor, info = authorized_employee(request, db, IMPORT)
    return process(db, actor.id, file, can_add=has_permission(info, "project:create"))


@router.post("/confirm", dependencies=[Depends(same_origin)])
def confirm(file: ConfirmFile, request: Request, db: Session = Depends(database)):
    actor, info = authorized_employee(request, db, IMPORT)
    return process(db, actor.id, file, set(file.rows), can_add=has_permission(info, "project:create"))
