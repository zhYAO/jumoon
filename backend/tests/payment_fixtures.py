"""Shared payment fixtures for API tests."""
import base64
from io import BytesIO

from openpyxl import Workbook
from sqlalchemy import text

from app.payment_workbook import LEGACY_COLUMNS
from app.project_creators import add_creators

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
SCREENSHOT = {"name": "合作.png", "content": PNG}


def legacy_workbook(name, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "付款明细表"
    sheet.append(list(LEGACY_COLUMNS.values()))
    for index, row in enumerate(rows, 2):
        for column, key in enumerate(LEGACY_COLUMNS, 1):
            value = row.get(key, row.get("creatorName") if key == "payeeName" else None)
            if value is not None:
                cell = sheet.cell(index, column, str(value))
                cell.data_type = "s"
    stream = BytesIO()
    book.save(stream)
    book.close()
    return {"name": name+".xlsx", "content": base64.b64encode(stream.getvalue()).decode()}


def payment_project(db, uid, name, creators=("收款人",)):
    pid = db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES (:name,:id) RETURNING id"),
                    {"name": name, "id": uid})
    add_creators(db, pid, list(creators), uid)
    return pid
