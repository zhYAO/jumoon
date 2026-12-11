"""Excel columns used by the payment template, import and export."""
from copy import copy
from hashlib import sha256
from zlib import error as ZlibError
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from zipfile import BadZipFile, ZipFile, ZIP_STORED, ZIP_DEFLATED
from xml.etree.ElementTree import ParseError
from defusedxml.common import DefusedXmlException

from fastapi import HTTPException, Response
from app.payment_files import CHUNK, download_headers
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.utils.exceptions import InvalidFileException

COLUMNS = {
    "number":"申请编号", "project":"项目名称", "applicant":"原发起人", "creatorName":"收款人",
    "amount":"付款金额", "currency":"币种", "method":"付款方式", "state":"付款状态", "paidAt":"付款完成时间",
    "payeeInfo":"收款资料", "country":"红人国家", "urgent":"加急/正常", "month":"合作月份", "remark":"备注",
}
STATES = {"pending":"待审核","paid":"已付款","approved":"待付款","returned":"待补充","withdrawn":"已撤回"}
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHANGHAI = timezone(timedelta(hours=8))
MAX_ROWS = 5000
SHEET_NAME = "付款明细表"


def upload_sha256(file):
    checksum = sha256()
    size = 0
    file.file.seek(0)
    while block := file.file.read(CHUNK):
        size += len(block)
        if size > 15 * CHUNK:
            raise HTTPException(413, "工作簿不能超过 15 MiB")
        checksum.update(block)
    file.file.seek(0)
    return checksum.hexdigest()


def check_archive(archive):
    members = archive.infolist()
    if len(members) > 200:
        raise HTTPException(422, "工作簿内部文件不能超过 200 个")
    limit = 64 * CHUNK
    if sum(info.file_size for info in members) > limit:
        raise HTTPException(422, "工作簿解压后不能超过 64 MiB")
    total = 0
    for info in members:
        if info.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
            raise HTTPException(422, "工作簿压缩格式无效")
        # ZipExtFile normally truncates output at the untrusted declared size.
        probe = copy(info)
        probe.file_size = limit + CHUNK + 1
        actual = 0
        with archive.open(probe) as member:
            while block := member.read(CHUNK):
                actual += len(block)
                total += len(block)
                if total > limit:
                    raise HTTPException(422, "工作簿解压后不能超过 64 MiB")
        if actual != info.file_size:
            raise HTTPException(422, "工作簿条目大小无效")


def workbook(name, rows):
    book = Workbook(write_only=True)
    sheet = book.create_sheet(SHEET_NAME)
    sheet.freeze_panes = "D2"
    sheet.append(list(COLUMNS.values()))
    for record in rows:
        values = []
        for key in COLUMNS:
            value = record.get(key)
            if isinstance(value, datetime):
                value = value.astimezone(SHANGHAI).replace(tzinfo=None)
            # Excel 数值单元格只保留 15 位有效数字，大额付款用文本保留到分。
            if isinstance(value, Decimal) and len(value.as_tuple().digits) > 15:
                value = format(value, "f")
            cell = WriteOnlyCell(sheet,value=value)
            if isinstance(value,str):
                cell.data_type = "s"
            values.append(cell)
        sheet.append(values)
    stream = BytesIO()
    book.save(stream)
    return Response(stream.getvalue(), media_type=MIME, headers=download_headers(name + ".xlsx"))


def rows_from_upload(file):
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(422, "请选择 .xlsx 付款明细表")
    try:
        with ZipFile(file.file) as archive:
            check_archive(archive)
        book = load_workbook(file.file,read_only=True,data_only=False,keep_links=False)
        try:
            # 兼容此前下载的模板，结果显示实际工作表名，便于定位原表行。
            title = next((name for name in (SHEET_NAME, "付款汇总") if name in book.sheetnames), None)
            if title is None:
                raise HTTPException(422,"缺少工作表「付款明细表」")
            sheet = book[title]
            sheet.reset_dimensions()
            rows = sheet.iter_rows()
            header = [cell.value for cell in next(rows, ())]
            missing = [v for v in list(COLUMNS.values())[:10] if v not in header]
            if missing or len(set(header)) != len(header):
                raise HTTPException(422,"请核对表头，使用付款明细表模板")
            indices = {k:header.index(v) for k,v in COLUMNS.items() if v in header}
            result = []
            for n,row in enumerate(rows,2):
                if n > MAX_ROWS + 1:
                    raise HTTPException(422,"单次最多导入 5000 行")
                if not any(cell.value is not None for cell in row):
                    continue
                fields = {k:row[i].value for k,i in indices.items() if i<len(row)}
                formula = any(cell.data_type in ("f","e") for cell in row)
                result.append((n,fields,formula))
            return title, result
        finally:
            book.close()
    except HTTPException:
        raise
    except (RuntimeError,ZlibError,ValueError,TypeError,KeyError,IndexError,InvalidFileException,ParseError,DefusedXmlException,BadZipFile,OSError,EOFError,ArithmeticError):
        raise HTTPException(422,"无法读取付款明细表，请检查文件格式")
