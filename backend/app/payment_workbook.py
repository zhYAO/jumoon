"""JUMOON's 20-column 数据表 and the two previous payment import formats."""
import base64
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from typing import get_args
from zipfile import BadZipFile, ZipFile
from xml.etree.ElementTree import ParseError
from defusedxml.common import DefusedXmlException

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import BaseModel, Field

from app.downloads import encoded_file
from app.payment_forms import Currency, Method

COLUMNS = {
    "state": "申请状态", "flow": "审批流程", "applicant": "发起人", "creatorName": "红人支付",
    "country": "红人国家", "amount": "付款金额", "currency": "付款-币种", "method": "付款方式",
    "project": "项目名称", "urgent": "加急/正常", "payeeInfo": "红人付款信息", "stage": "审批节点",
    "remark": "备注", "receipt": "付款截图(如有)", "handler": "当前处理人", "cooperation": "达人合作截图",
    "createdAt": "发起时间", "completedAt": "完成时间", "period": "合作月份/完成月份", "day": "日期",
}
LEGACY_COLUMNS = {
    "number":"申请编号", "project":"项目名称", "applicant":"原发起人", "payeeName":"收款人",
    "amount":"付款金额", "currency":"币种", "method":"付款方式", "state":"付款状态", "paidAt":"付款完成时间",
    "payeeInfo":"收款资料", "country":"达人国家", "urgent":"加急/正常", "month":"合作月份", "remark":"备注",
    "creatorName":"达人名称", "cooperationDate":"合作日期", "cooperationCompletedDate":"合作完成日期",
}
STATES = {"paid":"已通过", "pending":"审批中", "approved":"待付款", "returned":"已拒绝", "withdrawn":"已撤回"}
FLOW = "红人付款申请"
METHOD_LABELS = {key: {"PayPal": "Paypal", "Wise": "wise"}.get(key, key) for key in get_args(Method)}
OPTIONS = {"A": STATES.values(), "B": [FLOW], "G": get_args(Currency), "H": METHOD_LABELS.values()}
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHANGHAI = timezone(timedelta(hours=8))
MAX_ROWS = 5000
SHEET_NAME = "数据表"


class WorkbookFile(BaseModel):
    name: str = Field(max_length=255)
    content: str = Field(repr=False)


def workbook(name, rows):
    return encoded_file(name + ".xlsx", MIME, workbook_bytes(rows))


def workbook_bytes(rows):
    book = Workbook(write_only=True)
    sheet = book.create_sheet(SHEET_NAME)
    sheet.row_dimensions[1].height = 13
    header = []
    for i, label in enumerate(COLUMNS.values(), 1):
        sheet.column_dimensions[get_column_letter(i)].width = 19
        cell = WriteOnlyCell(sheet, value=label)
        cell.font = Font(name="Calibri", size=10)
        cell.alignment = Alignment(vertical="center")
        header.append(cell)
    sheet.append(header)
    for column, options in OPTIONS.items():
        rule = DataValidation(type="list", formula1='"' + ",".join(options) + '"', showErrorMessage=True)
        rule.add(f"{column}2:{column}{MAX_ROWS + 1}")
        sheet.data_validations.append(rule)
    for record in rows:
        values = []
        for key in COLUMNS:
            value = record.get(key)
            if key == "flow":
                value = FLOW
            elif key == "state":
                value = STATES.get(value, value)
            elif key == "method":
                value = METHOD_LABELS.get(value, value)
            elif key == "urgent" and isinstance(value, bool):
                value = "加急" if value else "正常"
            if isinstance(value, datetime):
                if value.tzinfo:
                    value = value.astimezone(SHANGHAI).replace(tzinfo=None)
                value = value.replace(microsecond=0)
            # Excel 数值单元格只保留 15 位有效数字，大额付款用文本保留到分。
            if isinstance(value, Decimal) and len(value.as_tuple().digits) > 15:
                value = format(value, "f")
            cell = WriteOnlyCell(sheet,value=value)
            if isinstance(value,str):
                cell.data_type = "s"
            if key in ("createdAt", "completedAt"):
                cell.number_format = "yyyy-MM-dd HH:mm"
            elif key == "day":
                cell.number_format = "yyyy-MM-dd"
            elif key in ("receipt", "cooperation") and value and record.get("detailUrl"):
                cell.hyperlink = record["detailUrl"]
                cell.font = Font(name="DengXian", size=11, color="FF0000FF", underline="single")
            values.append(cell)
        sheet.append(values)
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


# The source export uses literal HTTPS hyperlinks for its two attachment columns.
# Never evaluate a formula, follow a URL or treat a link as uploaded evidence.
# Some producers include "=" in the XML formula itself. openpyxl adds another.
ATTACHMENT_LINK = re.compile(r'={1,2}HYPERLINK\(\s*"https://[^"\s]+"\s*,\s*"[0-9]+\s*个附件"\s*\)', re.I)


def read_fields(row, indices):
    fields = {}
    formula = False
    for key, i in indices.items():
        if i >= len(row):
            continue
        cell = row[i]
        if cell.data_type in ("f", "e"):
            if key not in ("receipt", "cooperation") or not ATTACHMENT_LINK.fullmatch(str(cell.value)):
                formula = True
        else:
            fields[key] = cell.value
    return fields, formula


def rows_from_upload(file):
    if not file.name.lower().endswith(".xlsx"):
        raise HTTPException(422, "请选择 .xlsx 付款明细表")
    try:
        raw = base64.b64decode(file.content,validate=True)
        with ZipFile(BytesIO(raw)) as archive:
            members = archive.infolist()
            if len(members) > 200:
                raise HTTPException(422,"工作簿内部文件过多，请拆分付款明细表")
        book = load_workbook(BytesIO(raw),read_only=True,data_only=False,keep_links=False)
        try:
            # 兼容此前下载的模板，结果显示实际工作表名，便于定位原表行。
            title = next((name for name in (SHEET_NAME, "付款明细表", "付款汇总") if name in book.sheetnames), None)
            if title is None:
                raise HTTPException(422,"缺少工作表「数据表」，也可使用旧版付款明细表模板")
            sheet = book[title]
            sheet.reset_dimensions()
            rows = sheet.iter_rows()
            header = [str(cell.value or "").strip() for cell in next(rows, ())]
            columns = COLUMNS if title == SHEET_NAME else LEGACY_COLUMNS
            if columns is LEGACY_COLUMNS:
                header = ["达人国家" if v == "红人国家" else v for v in header]
            # S/T are kept in the output for compatibility, but are not payment inputs.
            required = list(columns.values())[:10 if columns is LEGACY_COLUMNS else 18]
            missing = [v for v in required if v not in header]
            if missing:
                raise HTTPException(422, "请核对表头，缺少" + "、".join(missing))
            labels = [v for v in header if v]
            if len(set(labels)) != len(labels):
                raise HTTPException(422, "请核对表头，列名不能重复")
            indices = {k:header.index(v) for k,v in columns.items() if v in header and k not in ("period", "day")}
            result = []
            for n,row in enumerate(rows,2):
                if n > MAX_ROWS + 1:
                    raise HTTPException(422,"单次最多导入 5000 行")
                if not any(i < len(row) and row[i].value is not None for i in indices.values()):
                    continue
                fields, formula = read_fields(row, indices)
                result.append((n,fields,formula))
            return title, result
        finally:
            book.close()
    except HTTPException:
        raise
    except (ValueError,TypeError,KeyError,IndexError,InvalidFileException,ParseError,DefusedXmlException,BadZipFile,OSError,EOFError,ArithmeticError):
        raise HTTPException(422,"无法读取付款明细表，请检查文件格式")
