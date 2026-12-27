import base64
from decimal import Decimal
from uuid import uuid4
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import text

from app.payment_workbook import WorkbookFile, rows_from_upload
from payment_fixtures import SCREENSHOT, legacy_workbook, payment_project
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
    payment_project(db, uid, "夏季", ("=Bank",))
    row=dict(number="IMPORT-1",project="夏季",applicant=employee_login["email"],creatorName="=Bank",
             amount="12.27",currency="USD",method="Bank",state="待审核",payeeInfo="完整付款资料")
    paid={**row,"number":"IMPORT-2","state":"已付款","paidAt":"2026-01-01T02:00:00Z"}
    records=[row,paid,row,paid,{**paid,"number":"MISSING-TIME","paidAt":""},{**row,"number":"MISSING-PROJECT","project":"无"}]
    file=legacy_workbook("验收",records)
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
        assert values[1][10]=="完整付款资料"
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
    _, first_login=account(db,"operator")
    _, second_login=account(db,"operator")
    _, unrelated_login=account(db,"finance")
    finance=auth(client,finance_login)
    first=auth(client,first_login)
    unrelated=auth(client,unrelated_login)
    first_project = payment_project(db, uid, "秋季", ("验收收款人",))
    payment_project(db, uid, "冬季", ("验收收款人",))
    paid=dict(number="AUTUMN-JPY",project="秋季",applicant=first_login["email"],creatorName="验收收款人",
              amount="90071992547409.93",currency="JPY",method="Bank",state="已付款",paidAt="2026-01-01 10:00:00")
    second={**paid,"number":"WINTER-EUR","project":"冬季","applicant":second_login["email"],"currency":"EUR","amount":"12.34"}
    pending={**paid,"number":"AUTUMN-GBP","currency":"GBP","state":"待审核","payeeInfo":"合成收款资料"}
    file=legacy_workbook("总览验收",[paid,second,pending])
    confirmed=client.post(PATH+"confirm",headers=finance,
                          json={"name":file["name"],"content":file["content"],"rows":[2,3,4]})
    assert confirmed.status_code == 200
    assert [r["outcome"] for r in confirmed.json()["data"]] == ["paid","paid","pending"]

    def exported(headers, project="all", currency="all"):
        response=client.get(PATH+"export",headers=headers,
                            params={"view":"paid","projectId":project,"currency":currency})
        assert response.status_code == 200
        with BytesIO(base64.b64decode(response.json()["data"]["content"])) as stream:
            book=load_workbook(stream)
            rows=list(book.active.values)[1:]
            book.close()
        return {row[8]:(row[6],row[5]) for row in rows}

    expected={"秋季":("JPY","90071992547409.93"),"冬季":("EUR",12.34)}
    assert exported(finance)==expected
    assert exported(finance,project=first_project)=={"秋季":expected["秋季"]}
    assert exported(finance,currency="EUR")=={"冬季":expected["冬季"]}
    assert exported(first)=={"秋季":expected["秋季"]}
    assert exported(unrelated)=={}
    for length in (0, 1, 127, 128, 129, 130, 159, 160):
        params = {"view": "paid", "keyword": "字" * length, "binary": True}
        result = client.get(PATH + "export", headers=finance, params=params)
        assert result.status_code == (200 if length <= 128 else 422)
        assert client.get(PAID, headers=finance, params={"keyword": params["keyword"]}).status_code == result.status_code
    for invalid_project in ("0", "-1"):
        response = client.get(PATH + "export", headers=finance,
                              params={"view": "paid", "projectId": invalid_project})
        assert response.status_code == 422
        assert response.json()["data"] is None


def test_workbook_preserves_large_amount_and_reads_previous_sheet_name():
    amount = Decimal("9876543210987654.32")
    file = legacy_workbook("付款明细表", [{"amount":amount}])
    book = load_workbook(BytesIO(base64.b64decode(file["content"])))
    assert book.active["E2"].value == str(amount)
    book.active.title = "付款汇总"
    stream = BytesIO()
    book.save(stream)
    book.close()
    title, rows = rows_from_upload(WorkbookFile(name=file["name"], content=base64.b64encode(stream.getvalue()).decode()))
    assert title == "付款汇总" and rows[0][1]["amount"] == str(amount)


def test_only_explicit_legacy_creators_need_matching_and_dates_survive(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    actor = auth(client, login)
    pid = payment_project(db, uid, "旧项目", ())
    row = dict(project="旧项目", applicant=login["email"], payeeName="历史收款人", country="美国", state="待审核",
               method="Wise", currency="USD", amount="123.45", payeeInfo="历史收款资料")
    old = legacy_workbook("旧付款", [{**row, "number":"LEGACY", "month":"2026-08"}])
    book = load_workbook(BytesIO(base64.b64decode(old["content"])))
    book.active.delete_cols(15,3)
    book.active["K1"] = "红人国家"
    stream = BytesIO()
    book.save(stream)
    book.close()
    payload = {"name":old["name"],"content":base64.b64encode(stream.getvalue()).decode(),"rows":[2]}
    assert client.post(PATH+"confirm", headers=actor, json=payload).json()["data"][0]["outcome"] == "pending"
    current = {**row,"number":"CURRENT","creatorName":"另一位达人","cooperationDate":"2026-08-03","cooperationCompletedDate":"2026-08-08"}
    data = legacy_workbook("新付款", [current, {**current,"number":"INVALID","cooperationCompletedDate":"2026-08-02"}])
    preview = client.post(PATH+"preview", headers=actor, json=data).json()["data"]
    assert preview[0]["unmatchedCreator"] == "另一位达人" and "不能早于" in preview[1]["reason"]
    assert not db.scalar(text("SELECT count(*) FROM finance_creator"))
    data["creators"] = [{"projectId": pid, "source": "另一位达人", "target": "add"}]
    confirmed = client.post(PATH+"confirm", headers=actor, json={**data, "rows":[2,3]}).json()["data"]
    assert [r["outcome"] for r in confirmed] == ["pending", "error"]
    assert list(db.scalars(text("SELECT name FROM finance_creator"))) == ["另一位达人"]
    output = client.get(PATH+"export?view=all", headers=actor).json()["data"]
    book = load_workbook(BytesIO(base64.b64decode(output["content"])))
    header, first, second = list(book.active.values)
    assert header[3] == "红人支付" and header[10] == "红人付款信息"
    assert first[3] == "另一位达人" and first[10] == "收款人：历史收款人\n历史收款资料"
    assert second[3] == "历史收款人" and second[4] == "美国" and second[10] == "历史收款资料"
    assert first[18:] == second[18:] == (None, None)
    saved = db.execute(text("""SELECT cooperation_month, cooperation_date, cooperation_completed_date
                               FROM finance_request ORDER BY id""")).all()
    assert saved[0] == ("2026-08", None, None)
    assert [str(d) for d in saved[1][1:]] == ["2026-08-03", "2026-08-08"]
    book.close()


def test_import_exemption_ends_when_applicant_resubmits_and_never_allows_paid_deletion(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    manager = auth(client, login)
    _, operator_login = account(db, "operator")
    operator = auth(client, operator_login)
    _, super_login = account(db, "super_admin")
    root = auth(client, super_login)
    pid = db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES ('补录',:uid) RETURNING id"), {"uid":uid})
    base = dict(project="补录", applicant=operator_login["email"], creatorName="达人甲", payeeName="收款乙",
                method="Bank", currency="USD", amount="78.21", payeeInfo="历史", month="2025-08")
    upload = legacy_workbook("历史补录", [{**base, "number":"PAST", "state":"已付款", "paidAt":"2025-08-05 10:00:00"},
                                  {**base, "number":"PRESENT", "state":"待审核"}])
    upload["creators"] = [{"projectId": pid, "source": "达人甲", "target": "add"}]
    result = client.post(PATH + "confirm", headers=manager, json={**upload, "rows":[2,3]}).json()["data"]
    assert [item["outcome"] for item in result] == ["paid", "pending"]
    requests = "/admin-api/finance/requests"
    rows = client.get(requests+"/page", headers=operator).json()["data"]["list"]
    pending, paid = rows
    assert not paid["canDelete"] and pending["canDelete"]
    delete_path = f"{requests}/{paid['id']}?version={paid['version']}"
    for actor in (manager, operator):
        assert client.delete(delete_path, headers=actor).status_code == 403
    assert client.delete(delete_path, headers=root).status_code == 200

    path = f"{requests}/{pending['id']}"
    def act(action, version, **fields):
        return client.put(path+"/action", headers=operator, json={
            "requestId":str(uuid4()), "action":action, "version":version, **fields})

    assert act("withdraw", 1).status_code == 200
    form = {key:base[key] for key in ("creatorName","payeeName","method","currency","amount","payeeInfo")}
    form["projectId"] = pid
    assert act("resubmit", 2, payment={**form, "attachment":SCREENSHOT}).status_code == 422
    members = {"creatorNames":["达人甲","收款乙"]}
    assert client.post(f"/admin-api/project/{pid}/creators", headers=manager, json=members).status_code == 200
    assert act("resubmit", 2, payment=form).status_code == 422
    assert act("resubmit", 2, payment={**form, "attachment":SCREENSHOT}).status_code == 200
    detail = client.get(path, headers=operator).json()["data"]
    assert detail["cooperationMonth"] == "2025-08" and detail["cooperationDate"] is None
    assert detail["state"] == "pending" and detail["payeeName"] == "收款乙"
    original = detail["history"][0]["snapshot"]
    assert original["creatorName"] == "达人甲" and original["payeeName"] == "收款乙"
    assert original["month"] == "2025-08" and "payeeInfo" not in original
    assert "previous" not in detail["history"][-1]["snapshot"]


def test_first_resubmission_preserves_old_unversioned_import_before_changing_creator(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    actor = auth(client, login)
    pid = db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES ('老项目',:uid) RETURNING id"), {"uid":uid})
    rid = db.scalar(text("""
        INSERT INTO finance_request(application_no,project_id,applicant_id,creator_name,amount,currency,
            method,payee_info,cooperation_month,state)
        VALUES ('OLD-IMPORT',:pid,:uid,'原收款人',78.21,'USD','Bank','旧收款资料','2025-08','withdrawn') RETURNING id
    """), {"pid":pid, "uid":uid})
    db.execute(text("""INSERT INTO finance_request_event (request_id,actor_id,action,note)
        VALUES (:rid,:uid,'导入付款明细表','old.xlsx')"""), {"rid":rid, "uid":uid})
    members = {"creatorNames":["新达人"]}
    assert client.post(f"/admin-api/project/{pid}/creators", headers=actor, json=members).status_code == 200
    path = f"/admin-api/finance/requests/{rid}"
    form = dict(projectId=pid, creatorName="新达人", payeeName="新达人", amount="80.00", method="Bank",
                currency="USD", payeeInfo="新收款资料", attachment=SCREENSHOT)
    action = dict(requestId=str(uuid4()), action="resubmit", version=1, payment=form)
    for _ in range(2):
        assert client.put(path+"/action", headers=actor, json=action).status_code == 200
    detail = client.get(path, headers=actor).json()["data"]
    assert detail["creatorName"] == "新达人" and not detail["cooperationMonth"]
    original, resubmitted = detail["history"]
    assert original["note"] == "old.xlsx" and original["snapshot"] is None
    previous = resubmitted["snapshot"]["previous"]
    assert previous["creatorName"] == previous["payeeName"] == "原收款人"
    assert previous["month"] == "2025-08" and previous["amount"] == "78.21"
    assert "payeeInfo" not in previous and "payeeInfo" not in resubmitted["snapshot"]
