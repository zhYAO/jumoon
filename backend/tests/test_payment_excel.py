import json
from types import SimpleNamespace
from zipfile import ZipFile, ZIP_DEFLATED

import pytest
from fastapi import HTTPException, UploadFile
from sqlalchemy import event
from decimal import Decimal
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import text

from app.payment_workbook import upload_sha256, rows_from_upload, workbook
from test_finance_and_reset import PAID, SUMMARY, account, auth, role

from app.payment_excel import insert_batch, selected_rows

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
    paid={**row,"number":"IMPORT-2","state":"已付款","paidAt":"2026-01-01T02:00:00Z"}
    records=[row,paid,row,paid,{**paid,"number":"MISSING-TIME","paidAt":""},{**row,"number":"MISSING-PROJECT","project":"无"}]
    file=workbook("验收",records)
    files={"file":("验收.xlsx",file.body)}
    assert client.post(PATH+"preview",headers=operator,files=files).status_code == 403
    preview=client.post(PATH+"preview",headers=actor,files=files)
    assert preview.status_code==200,preview.text
    data=preview.json()["data"]
    rows=data.pop("rows")
    form={**data,"rows":json.dumps([2,3])}
    assert [r["outcome"] for r in rows]==["pending","paid","skip","skip","error","error"]
    assert rows[1]["paidAt"] == rows[3]["paidAt"] == "2026-01-01 10:00:00"
    assert client.get(PAID,headers=actor).json()["data"]["total"]==0
    confirmed=client.post(PATH+"confirm",headers=actor,files=files,data=form)
    assert confirmed.json()["data"]==rows
    repeat=client.post(PATH+"confirm",headers=actor,files=files,data=form)
    assert [r["outcome"] for r in repeat.json()["data"]]==["skip"]*4+["error"]*2
    assert client.get(PAID,headers=actor).json()["data"]["total"]==1
    def exported(headers, method="", keyword=""):
        data=client.get(PATH+"export",headers=headers,
                        params={"view":"paid","currency":"USD","method":method,"keyword":keyword}).content
        with BytesIO(data) as stream:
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
    for keyword, expected_count in [("IMPORT-2 =Bank",0),("import-2",1),("=bank",1)]:
        result=client.get(PAID,headers=actor,params={"currency":"USD","keyword":keyword}).json()["data"]
        assert result["total"] == len(exported(actor,keyword=keyword))-1 == expected_count
    rejected=client.get(PATH+"export",headers=actor,params={"view":"paid","keyword":"a"*129})
    assert rejected.status_code == 422 and rejected.json()["msg"] == "搜索关键词最多 128 个字符"
    assert client.post(PATH+"preview",headers=actor,files={"file":("bad.xlsx",b"invalid")}).status_code==422


def test_paid_overview_export_filters_projects_and_currencies_within_scope(employee):
    client, db, uid, finance_login = employee
    role(db,uid,"finance")
    first_uid, first_login=account(db,"operator")
    _, second_login=account(db,"operator")
    _, unrelated_login=account(db,"finance")
    finance=auth(client,finance_login)
    first=auth(client,first_login)
    unrelated=auth(client,unrelated_login)
    first_project=db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES ('秋季',:uid) RETURNING id"),{"uid":uid})
    db.execute(text("INSERT INTO finance_project(name,owner_id) VALUES ('冬季',:uid)"),{"uid":uid})
    paid=dict(number="AUTUMN-JPY",project="秋季",applicant=first_login["email"],creatorName="验收收款人",
              amount="90071992547409.93",currency="JPY",method="Bank",state="已付款",paidAt="2026-01-01 10:00:00")
    second={**paid,"number":"WINTER-EUR","project":"冬季","applicant":second_login["email"],"currency":"EUR","amount":"12.34"}
    pending={**paid,"number":"AUTUMN-GBP","currency":"GBP","state":"待审核","payeeInfo":"合成收款资料"}
    file=workbook("总览验收",[paid,second,pending])
    files={"file":("总览验收.xlsx",file.body)}
    data=client.post(PATH+"preview",headers=finance,files=files).json()["data"]
    data.pop("rows")
    writes=[]
    def count_writes(conn,cursor,statement,params,context,many):
        if statement.lstrip().startswith("INSERT INTO finance_"):
            writes.append(statement)
    event.listen(db,"before_cursor_execute",count_writes)
    try:
        confirmed=client.post(PATH+"confirm",headers=finance,files=files,data={**data,"rows":"[2,3,4]"})
    finally:
        event.remove(db,"before_cursor_execute",count_writes)
    assert len(writes)==3 and all("unnest(" in sql for sql in writes)
    assert db.execute(text("SELECT applicant_id,recorded_by FROM finance_paid_payment WHERE application_no='AUTUMN-JPY'")).one()==(first_uid,uid)
    assert confirmed.status_code == 200
    assert [r["outcome"] for r in confirmed.json()["data"]] == ["paid","paid","pending"]

    def exported(headers, project="all", currency="all", **filters):
        response=client.get(PATH+"export",headers=headers,
                            params={"view":"paid","projectId":project,"currency":currency,**filters})
        assert response.status_code == 200
        with BytesIO(response.content) as stream:
            book=load_workbook(stream)
            rows=list(book.active.values)[1:]
            book.close()
        return {row[0]:(row[5],row[4]) for row in rows}

    expected={"AUTUMN-JPY":("JPY","90071992547409.93"),"WINTER-EUR":("EUR",12.34)}
    assert exported(finance)==expected
    assert exported(finance,project=first_project)=={"AUTUMN-JPY":expected["AUTUMN-JPY"]}
    assert exported(finance,currency="EUR")=={"WINTER-EUR":expected["WINTER-EUR"]}
    assert exported(first)=={"AUTUMN-JPY":expected["AUTUMN-JPY"]}
    assert exported(unrelated)=={}
    requests_page = "/admin-api/finance/requests/page"
    db.execute(text("UPDATE finance_paid_payment SET paid_at='1990-07-01T15:30:00Z' WHERE application_no='AUTUMN-JPY'"))
    for day, numbers in [("1990-07-01", set()), ("1990-07-02", {"AUTUMN-JPY"})]:
        query = {"projectId": "all", "currency": "all", "paidOn": day}
        page = client.get(PAID, headers=finance, params=query).json()["data"]
        assert {r["applicationNo"] for r in page["list"]} == set(exported(finance, paidOn=day)) == numbers

    db.execute(text("UPDATE iam_role SET data_scope=1 WHERE code='operator'"))
    for manager in (False, True):
        if manager:
            role(db, first_uid, "manager")
        query = {"projectId":"all", "currency":"all"}
        overview = client.get(SUMMARY, headers=first, params=query)
        if manager:
            assert overview.json()["data"]["count"] == 2
        else:
            assert overview.status_code == 403
        page = client.get(PAID, headers=first, params=query).json()["data"]
        params = {"view":"all", "state":"paid"}
        full = client.get(requests_page, headers=first, params=params).json()["data"]
        lean = client.get(requests_page, headers=first, params={**params, "includeProjects":False}).json()["data"]
        assert full["projects"] and lean == {**full, "projects": None}
        numbers = set(expected) if manager else {"AUTUMN-JPY"}
        assert {r["applicationNo"] for r in page["list"]} == set(exported(first)) == numbers
        assert {r["applicationNo"] for r in lean["list"]} == numbers
    # Full payment scope from a regular role still does not grant export of others' records.
    db.execute(text("DELETE FROM iam_user_role WHERE user_id=:uid AND role_id=(SELECT id FROM iam_role WHERE code='manager')"),
               {"uid": first_uid})
    role(db, first_uid, "bd")
    db.execute(text("UPDATE iam_role SET data_scope=1 WHERE code='bd'"))
    assert client.get(PAID, headers=first, params=query).json()["data"]["total"] == 2
    assert set(exported(first)) == {"AUTUMN-JPY"}
    for invalid_project in ("0", "-1"):
        response = client.get(PATH + "export", headers=finance,
                              params={"view": "paid", "projectId": invalid_project})
        assert response.status_code == 422
        assert response.json()["data"] is None


def test_workbook_preserves_large_amount_and_reads_previous_sheet_name():
    amount = Decimal("9876543210987654.32")
    file = workbook("付款明细表", [{"amount":amount}])
    book = load_workbook(BytesIO(file.body))
    assert book.active["E2"].value == str(amount)
    book.active.title = "付款汇总"
    stream = BytesIO()
    book.save(stream)
    book.close()
    title, rows = rows_from_upload(UploadFile(filename="验收.xlsx",file=stream))
    assert title == "付款汇总" and rows[0][1]["amount"] == str(amount)


def test_employee_attribution_and_drift(employee):
    client,db,uid,login = employee
    role(db,uid,"finance")
    actor = auth(client,login)
    former,former_login = account(db,"operator")
    active,_ = account(db,"operator")
    db.execute(text("UPDATE iam_user SET deleted_at=now(),enabled=false WHERE id=:id"),{"id":former})
    db.execute(text("INSERT INTO finance_project(name,owner_id) VALUES ('归属测试',:id)"),{"id":uid})
    row = dict(number="历史",project="归属测试",applicant=former_login["email"].upper(),creatorName="测试",
               amount="1.22",currency="USD",method="Wise",state="待审核",payeeInfo="测试")
    files = {"file":("归属.xlsx",workbook("归属",[row,{**row,"number":"在职","applicant":"验收"}]).body)}
    def preview():
        return client.post(PATH+"preview",files=files,headers=actor).json()["data"]
    data = preview()
    assert [r["outcome"] for r in data.pop("rows")] == ["pending","pending"]
    form = {**data,"rows":"[2,3]"}
    def confirm(form):
        return client.post(PATH+"confirm",files=files,data=form,headers=actor)
    assert confirm({**form,"fileSha256":"changed"}).status_code == 409
    duplicate,_ = account(db,"operator")
    assert preview()["rows"][1]["reason"] == "原发起人不唯一，请填写邮箱"
    assert confirm(form).status_code == 409
    db.execute(text("UPDATE iam_user SET deleted_at=now(),enabled=false WHERE id=ANY(:ids)"),{"ids":[duplicate,active]})
    assert preview()["rows"][1]["reason"] == "原发起人不存在"
    assert confirm(form).status_code == 409
    db.execute(text("UPDATE iam_user SET deleted_at=NULL,enabled=true WHERE id=:id"),{"id":active})
    assert confirm(form).status_code == 200
    assert dict(db.execute(text("SELECT application_no,applicant_id FROM finance_request")).tuples().all()) == {"历史":former,"在职":active}


def test_excel_size_limits():
    with pytest.raises(HTTPException) as exc:
        upload_sha256(UploadFile(filename="a.xlsx",file=BytesIO(bytes(15*1024*1024+1))))
    assert exc.value.status_code == 413
    stream = BytesIO()
    with ZipFile(stream,"w",ZIP_DEFLATED) as archive:
        with archive.open("document.xml","w") as member:
            for _ in range(65):
                member.write(bytes(1024*1024))
    for forged in (False,True):
        if forged:
            data = bytearray(stream.getvalue())
            offset = data.index(b"PK\x01\x02") + 24
            data[offset:offset+4] = (1024).to_bytes(4,"little")
            stream = BytesIO(data)
        with pytest.raises(HTTPException) as exc:
            rows_from_upload(UploadFile(filename="a.xlsx",file=stream))
        assert exc.value.status_code == 422 and "64 MiB" in exc.value.detail


def test_selected_rows_limits():
    assert len(selected_rows(json.dumps(list(range(1,5001))))) == 5000
    for raw in ("{}", "[0]", "[true]", "[1.2]", "bad", json.dumps([1]*5001)):
        with pytest.raises(HTTPException):
            selected_rows(raw)


def test_full_import_batch(employee):
    client,db,uid,login = employee
    role(db,uid,"finance")
    actor = auth(client,login)
    owner,credentials = account(db,"operator")
    db.execute(text("INSERT INTO finance_project(name,owner_id) VALUES ('批量测试',:id)"),{"id":uid})
    row = dict(project="批量测试",applicant=credentials["email"],creatorName="收款人",amount="9876543210987654.32",
               currency="CNY",method="Bank",payeeInfo="已复核",paidAt="2025-01-01T12:00:00Z")
    records = ({**row,"number":f"bulk-{i}","state":"已付款" if i%2 else "待审核"} for i in range(5000))
    files = {"file":("批量.xlsx",workbook("批量",records).body)}
    result = client.post(PATH+"preview",headers=actor,files=files)
    assert result.status_code == 200
    data = result.json()["data"]
    data["rows"] = json.dumps([r["row"] for r in data["rows"]])
    writes = []
    def count(conn,cursor,statement,params,context,many):
        if statement.lstrip().startswith("INSERT INTO finance_"):
            writes.append(statement)
    event.listen(db,"before_cursor_execute",count)
    try:
        result = client.post(PATH+"confirm",headers=actor,files=files,data=data)
    finally:
        event.remove(db,"before_cursor_execute",count)
    assert result.status_code == 200 and len(result.json()["data"]) == 5000
    assert len(writes) == 3 and all("unnest(" in sql for sql in writes)
    assert db.scalar(text("""SELECT count(*) FROM finance_paid_payment WHERE applicant_id=:owner
          AND recorded_by=:actor AND amount=9876543210987654.32"""),{"owner":owner,"actor":uid}) == 2500


def test_workbook_entry_and_row_limits():
    stream = BytesIO()
    with ZipFile(stream,"w") as archive:
        for i in range(201):
            archive.writestr(str(i),b"")
    with pytest.raises(HTTPException,match="200"):
        rows_from_upload(UploadFile(filename="a.xlsx",file=stream))
    file = workbook("行数",({"number":i} for i in range(5001)))
    with pytest.raises(HTTPException,match="5000"):
        rows_from_upload(UploadFile(filename="a.xlsx",file=BytesIO(file.body)))


def test_batch_associates_events_by_number():
    writes = []
    class Database:
        def execute(self, sql, params):
            writes.append((str(sql),params))
            return [SimpleNamespace(application_no="B",id=22), SimpleNamespace(application_no="A",id=11)]

    fields = dict(projectId=3,applicant=10,creatorName="原收款人",amount=Decimal("9876543210987654.32"),
                  currency="USD",method="Wise",payeeInfo="",country="",urgent=False,cooperationMonth="",remark="")
    insert_batch(Database(),[{**fields,"number":"A","state":"paid","paid":"2025-01-01T12:00:00Z"},
                             {**fields,"number":"B","state":"pending","paid":None}],9,"明细.xlsx")
    assert len(writes) == 3 and all("unnest(" in sql for sql,_ in writes)
    assert writes[1][1]["ids"] == [11,22]
    assert writes[2][1]["number"] == ["A"] and writes[2][1]["applicant"] == [10]
    assert writes[2][1]["actor"] == 9 and writes[2][1]["amount"] == [fields["amount"]]
