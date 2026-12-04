import base64
from decimal import Decimal
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import text

from app.payment_workbook import WorkbookFile, rows_from_upload, workbook
from test_finance_and_reset import PAID, account, auth, role

PATH = "/admin-api/finance/excel/"


def test_mixed_workbook_preview_commit_repeat_and_scoped_export(employee):
    client, db, uid, login = employee
    role(db,uid,"finance")
    actor=auth(client,login)
    _, employee_login=account(db,"operator")
    operator=auth(client,employee_login)
    _, outsider_login=account(db,"operator")
    outsider=auth(client,outsider_login)
    db.execute(text("INSERT INTO finance_project(name,owner_id) VALUES ('夏季',:id)"),{"id":uid})
    row=dict(number="IMPORT-1",project="夏季",applicant=employee_login["email"],creatorName="=Bank",
             amount="12.27",currency="USD",method="Bank",state="待审核",payeeInfo="完整付款资料")
    paid={**row,"number":"IMPORT-2","state":"已付款","paidAt":"2026-01-01 10:00:00"}
    records=[row,paid,row,paid,{**paid,"number":"MISSING-TIME","paidAt":""},{**row,"number":"MISSING-PROJECT","project":"无"}]
    file=workbook("验收",records)
    payload={"name":file["name"],"content":file["content"]}
    assert client.post(PATH+"preview",headers=operator,json=payload).status_code == 403
    preview=client.post(PATH+"preview",headers=actor,json=payload)
    assert preview.status_code==200,preview.text
    rows=preview.json()["data"]
    assert [r["outcome"] for r in rows]==["pending","paid","skip","skip","error","error"]
    assert client.get(PAID,headers=actor).json()["data"]["total"]==0
    confirmed=client.post(PATH+"confirm",headers=actor,json={**payload,"rows":[2,3]})
    assert confirmed.json()["data"]==rows
    repeat=client.post(PATH+"confirm",headers=actor,json={**payload,"rows":[2,3]})
    assert [r["outcome"] for r in repeat.json()["data"]]==["skip"]*4+["error"]*2
    assert client.get(PAID,headers=actor).json()["data"]["total"]==1
    def exported(headers, method=""):
        data=client.get(PATH+"export",headers=headers,params={"view":"paid","currency":"USD","method":method}).json()["data"]
        with BytesIO(base64.b64decode(data["content"])) as stream:
            book=load_workbook(stream)
            values=list(book.active.values)
            assert book.active["D2"].data_type!="f"
            book.close()
            return values
    for headers in (actor,operator):
        values=exported(headers)
        assert len(values)==2
        assert values[1][2:4]==(employee_login["email"],"=Bank")
        assert values[1][9]=="完整付款资料"
    assert len(exported(actor, "Wise,Bank")) == 2
    assert len(exported(actor, "Wise,PayPal")) == 1
    assert len(exported(outsider))==1
    assert client.post(PATH+"preview",headers=actor,json={"name":"bad.xlsx","content":"invalid"}).status_code==422


def test_workbook_preserves_large_amount_and_reads_previous_sheet_name():
    amount = Decimal("9876543210987654.32")
    file = workbook("付款明细表", [{"amount":amount}])
    book = load_workbook(BytesIO(base64.b64decode(file["content"])))
    assert book.active["E2"].value == str(amount)
    book.active.title = "付款汇总"
    stream = BytesIO()
    book.save(stream)
    book.close()
    title, rows = rows_from_upload(WorkbookFile(name=file["name"], content=base64.b64encode(stream.getvalue()).decode()))
    assert title == "付款汇总" and rows[0][1]["amount"] == str(amount)
