"""Validate spreadsheet payments before matching their creators within the selected project."""
import json
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import text

from app.payment_forms import Currency, Money, WorkbookPayment
from app.payment_workbook import FLOW, METHOD_LABELS, SHANGHAI, STATES

SHEET_STATES = {label: code for code, label in STATES.items()}
LEGACY_STATES = {"待审核": "pending", "已付款": "paid"}
METHODS = {key.casefold(): key for key in METHOD_LABELS}
PREVIEW_AMOUNT = TypeAdapter(tuple[Currency, Money])
DESTINATION = {"paid": "计入项目支出", "pending": "进入财务待办", "approved": "待登记付款",
               "withdrawn": "保留已撤回记录", "returned": "待发起人补充"}


def value(fields, key):
    raw = fields.get(key)
    return "" if raw is None else str(raw).strip()


def timestamp(raw, label):
    if raw is None or raw == "":
        return None
    try:
        stamp = raw if isinstance(raw, datetime) else datetime.fromisoformat(str(raw).strip())
        local = stamp.astimezone(SHANGHAI) if stamp.tzinfo else stamp.replace(tzinfo=SHANGHAI)
    except (OverflowError, ValueError):
        raise ValueError(label + "格式无效")
    if local > datetime.now(SHANGHAI):
        raise ValueError(label + "不能晚于现在")
    return local


def preview_row(sheet, n, fields, current):
    key = "completedAt" if current else "paidAt"
    try:
        completed = timestamp(fields.get(key), "完成时间")
        display = completed.strftime("%Y-%m-%d %H:%M:%S") if completed else ""
    except ValueError:
        display = value(fields, key)
    row = {"sheet": sheet, "row": n, "number": value(fields, "number"),
           "applicant": value(fields, "applicant"), "state": value(fields, "state"), "paidAt": display,
           "creatorName": value(fields, "creatorName") or value(fields, "payeeName")}
    # Keep a valid amount visible even when a different field needs correction.
    try:
        currency, amount = PREVIEW_AMOUNT.validate_python((value(fields, "currency").upper(), value(fields, "amount")))
    except ValidationError:
        return row
    row.update(currency=currency, amount=format(amount, ".2f"))
    return row


def imported_day(fields, key):
    raw = fields.get(key)
    return raw.date() if isinstance(raw, datetime) else value(fields, key) or None


def import_number(fields, applicant, paid):
    # The sheet has no ID. Ignore the row position, workflow state and current handler.
    # Keep seconds even though Excel displays only minutes. For old rows without a
    # submission timestamp, use the known settlement time when available.
    created = fields.get("createdAt")
    when = created or paid
    parts = [fields["projectId"], applicant, fields["creatorName"], fields["payeeName"],
             fields["currency"], format(fields["amount"], ".2f"), fields["method"], bool(created),
             when.astimezone(SHANGHAI).isoformat(timespec="seconds") if when else None]
    return "XLS-" + sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:32].upper()


@dataclass
class ImportPayment:
    fields: dict
    applicant: int
    state: str
    paid: datetime | None
    number: str
    metadata: dict

    @property
    def signature(self):
        return import_number(self.fields, self.applicant, self.paid)


def validate(fields, project, applicant, current):
    state = (SHEET_STATES if current else LEGACY_STATES).get(value(fields, "state"))
    if not state:
        raise ValueError("无法识别申请状态，请使用模板中的状态" if current else "仅支持待审核或已付款")
    if current and value(fields, "flow") not in ("", FLOW):
        raise ValueError("审批流程应为红人付款申请")
    created = timestamp(fields.get("createdAt"), "发起时间")
    completed = timestamp(fields.get("completedAt"), "完成时间") if current else None
    paid = None
    if state == "paid":
        paid = completed if current else timestamp(fields.get("paidAt"), "付款完成时间")
        if not paid:
            raise ValueError("已通过缺少完成时间，请补 R 列" if current else "已付款缺少付款完成时间")
    urgency = value(fields, "urgent")
    if urgency not in ("", "正常", "加急"):
        raise ValueError("请核对加急 / 正常")
    # K may end with the separator itself when a historical recipient has no details.
    raw_info = fields.get("payeeInfo")
    info = "" if raw_info is None else str(raw_info).lstrip()
    creator = value(fields, "creatorName")
    payee = value(fields, "payeeName")
    if current:
        payee = creator
        # Keep D as the creator. For a different recipient, K starts with a named line.
        if info.startswith("收款人：") and "\n" in info:
            first, info = info.split("\n", 1)
            payee = first.removeprefix("收款人：").strip()
    info = info.strip()
    method = value(fields, "method")
    try:
        payment = WorkbookPayment(
            projectId=project, creatorName=creator if current else (creator or payee), payeeName=payee,
            method=METHODS.get(method.casefold(), method), currency=value(fields, "currency").upper(),
            amount=value(fields, "amount"), payeeInfo=info or ("" if state in ("pending", "approved") else "未记录"),
            cooperationDate=imported_day(fields, "cooperationDate"),
            cooperationCompletedDate=imported_day(fields, "cooperationCompletedDate"),
            urgent=urgency == "加急", cooperationMonth=value(fields, "month"),
            country=value(fields, "country"), remark=value(fields, "remark"))
    except ValidationError as error:
        names = {"creatorName": "红人支付" if current else "达人名称", "payeeName": "收款人",
                 "method": "付款方式", "amount": "付款金额", "currency": "币种",
                 "payeeInfo": "红人付款信息" if current else "收款资料", "cooperationDate": "合作日期",
                 "cooperationCompletedDate": "合作完成日期", "cooperationMonth": "合作月份",
                 "country": "红人国家" if current else "达人国家", "remark": "备注"}
        errors = error.errors(include_input=False)
        if any(e["type"] == "cooperation_date_order" for e in errors):
            raise ValueError("合作完成日期不能早于合作日期")
        raise ValueError("请核对" + "、".join(names.get(e["loc"][0], "付款资料") for e in errors))
    values = {**payment.model_dump(), "payeeInfo": info, "createdAt": created}
    metadata = {key: value(fields, key) for key in ("stage", "handler") if value(fields, key)}
    if any(len(v) > 160 for v in metadata.values()):
        raise ValueError("审批节点或当前处理人过长")
    if completed and not paid:
        metadata["completedAt"] = completed.isoformat()
    # A second upload must not post the same source payment again after remapping.
    number = import_number({**values, "projectId": value(fields, "project")},
                           value(fields, "applicant").casefold(), paid) if current else value(fields, "number")
    return ImportPayment(values, applicant, state, paid, number, metadata)


def matching_numbers(db, payments):
    """Recognize exports of UI and legacy records too, including deleted payments."""
    if not payments:
        return set()
    stamps = {p.fields["createdAt"].replace(microsecond=0) for p in payments if p.fields["createdAt"]}
    rows = db.execute(text("""
        SELECT r.project_id AS "projectId", r.applicant_id, r.creator_name AS "creatorName",
            coalesce(r.payee_name, r.creator_name) AS "payeeName", r.currency, r.amount, r.method,
            r.created_at AS "createdAt", paid.paid_at
        FROM finance_request r LEFT JOIN finance_paid_payment paid ON paid.application_no=r.application_no
        WHERE date_trunc('second', r.created_at) = ANY(CAST(:times AS timestamptz[]))
           OR (:missing AND r.created_at IS NULL)
    """), {"times": list(stamps), "missing": any(not p.fields["createdAt"] for p in payments)}).mappings()
    return {import_number(row, row.applicant_id, row.paid_at) for row in rows}
