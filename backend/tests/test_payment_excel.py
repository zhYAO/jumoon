import base64
from decimal import Decimal
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import text

from app.payment_workbook import WorkbookFile, rows_from_upload, workbook
from test_finance_and_reset import PAID, SUMMARY, account, auth, role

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
    payload={"name":file["name"],"content":file["content"]}
    assert client.post(PATH+"preview",headers=operator,json=payload).status_code == 403
    preview=client.post(PATH+"preview",headers=actor,json=payload)
    assert preview.status_code==200,preview.text
    rows=preview.json()["data"]
    assert [r["outcome"] for r in rows]==["pending","paid","skip","skip","error","error"]
    assert rows[1]["paidAt"] == rows[3]["paidAt"] == "2026-01-01 10:00:00"
    assert client.get(PAID,headers=actor).json()["data"]["total"]==0
    confirmed=client.post(PATH+"confirm",headers=actor,json={**payload,"rows":[2,3]})
    assert confirmed.json()["data"]==rows
    repeat=client.post(PATH+"confirm",headers=actor,json={**payload,"rows":[2,3]})
    assert [r["outcome"] for r in repeat.json()["data"]]==["skip"]*4+["error"]*2
    assert client.get(PAID,headers=actor).json()["data"]["total"]==1
    def exported(headers, method="", keyword=""):
        data=client.get(PATH+"export",headers=headers,
                        params={"view":"paid","currency":"USD","method":method,"keyword":keyword}).json()["data"]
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
    for keyword, expected_count in [("IMPORT-2 =Bank",0),("import-2",1),("=bank",1)]:
        result=client.get(PAID,headers=actor,params={"currency":"USD","keyword":keyword}).json()["data"]
        assert result["total"] == len(exported(actor,keyword=keyword))-1 == expected_count
    rejected=client.get(PATH+"export",headers=actor,params={"view":"paid","keyword":"a"*129})
    assert rejected.status_code == 422 and rejected.json()["msg"] == "搜索关键词最多 128 个字符"
    assert client.post(PATH+"preview",headers=actor,json={"name":"bad.xlsx","content":"invalid"}).status_code==422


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
    confirmed=client.post(PATH+"confirm",headers=finance,
                          json={"name":file["name"],"content":file["content"],"rows":[2,3,4]})
    assert confirmed.status_code == 200
    assert [r["outcome"] for r in confirmed.json()["data"]] == ["paid","paid","pending"]

    def exported(headers, project="all", currency="all", **filters):
        response=client.get(PATH+"export",headers=headers,
                            params={"view":"paid","projectId":project,"currency":currency,**filters})
        assert response.status_code == 200
        with BytesIO(base64.b64decode(response.json()["data"]["content"])) as stream:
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
    book = load_workbook(BytesIO(base64.b64decode(file["content"])))
    assert book.active["E2"].value == str(amount)
    book.active.title = "付款汇总"
    stream = BytesIO()
    book.save(stream)
    book.close()
    title, rows = rows_from_upload(WorkbookFile(name=file["name"], content=base64.b64encode(stream.getvalue()).decode()))
    assert title == "付款汇总" and rows[0][1]["amount"] == str(amount)
