from base64 import b64decode, b64encode
from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import uuid4

from PIL import Image
from sqlalchemy import text

from payment_fixtures import PNG, SCREENSHOT, payment_project
from test_finance_and_reset import PAID, SUMMARY, account, auth, role

PATH = "/admin-api/finance/requests"


def test_payment_form_errors_identify_the_invalid_field(employee):
    client, db, uid, _ = employee
    _, manager_login = account(db, "manager")
    project = payment_project(db, uid, "凭证校验")
    headers = auth(client, manager_login)
    payment = dict(projectId=project, creatorName="收款人", amount="18.25", currency="USD",
                   method="Wise", payeeName="收款人", payeeInfo="合成收款资料", requestId=str(uuid4()), attachment=SCREENSHOT)
    invalid_png = {"name":"receipt.png", "content":b64encode(b"text fixture").decode()}
    format_error = "文件内容须与扩展名一致，并使用 PNG、JPG 或 PDF"

    def assert_field_error(response, message):
        assert response.status_code == 422
        assert response.json() == {"code":422, "msg":message, "data":None}

    rejected = client.post(PATH+"/create", headers=headers, json={**payment,"attachment":invalid_png})
    assert_field_error(rejected, "达人合作截图：请上传有效的 PNG、JPG 或 JPEG 图片")
    created = client.post(PATH+"/create", headers=headers, json=payment)
    assert created.status_code == 200, created.text
    item = f"{PATH}/{created.json()['data']}"
    approved = {"action":"approve", "version":1, "requestId":str(uuid4())}
    assert client.put(item+"/action", headers=headers, json=approved).status_code == 200
    paid_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    settlement = {"action":"pay", "version":2, "requestId":str(uuid4())}
    for fields, message in (
        ({"paidAt":paid_at.isoformat(), "receipt":invalid_png}, "付款凭证：" + format_error),
        ({"paidAt":(paid_at + timedelta(days=1)).isoformat()}, "付款完成时间：不能晚于当前时间"),
        ({}, "付款完成时间：请选择日期和时间"),
    ):
        response = client.put(item+"/action", headers=headers, json={**settlement,**fields})
        assert_field_error(response, message)
    assert client.get(item, headers=headers).json()["data"]["state"] == "approved"


def test_truncated_jpeg_is_rejected_on_create_and_when_reusing_a_legacy_screenshot(employee):
    client, db, uid, _ = employee
    _, login = account(db, "operator")
    headers = auth(client, login)
    project = payment_project(db, uid, "旧截图校验")
    fields = dict(projectId=project, creatorName="收款人", payeeName="收款人", amount="20",
                  currency="USD", method="Wise", payeeInfo="测试账号")
    stream = BytesIO()
    Image.new("RGB", (320, 320)).save(stream, format="JPEG")
    raw = stream.getvalue()
    # Intact JPEG header, truncated image data. Pillow's JPEG verify() alone accepts this.
    broken = raw[:len(raw) // 2]

    def create(content):
        image = {"name": "合作.JPEG", "content": b64encode(content).decode()}
        return client.post(PATH+"/create", headers=headers, json={**fields, "attachment": image, "requestId": str(uuid4())})

    assert create(broken).status_code == 422
    rid = create(raw).json()["data"]
    action = f"{PATH}/{rid}/action"
    assert client.put(action, headers=headers, json={"action":"withdraw", "version":1, "requestId":str(uuid4())}).status_code == 200
    db.execute(text("UPDATE finance_request_file SET content=:raw WHERE request_id=:rid"), {"raw": broken, "rid": rid})
    retry = {"action":"resubmit", "version":2, "requestId":str(uuid4()), "payment":fields}
    blocked = client.put(action, headers=headers, json=retry)
    assert blocked.status_code == 422 and "截图" in blocked.json()["msg"]
    retry["payment"] = {**fields, "attachment": SCREENSHOT}
    assert client.put(action, headers=headers, json=retry).status_code == 200


def test_large_payment_attachment_roundtrip(employee):
    client, db, uid, _ = employee
    _, login = account(db, "manager")
    project = payment_project(db, uid, "附件验收")
    headers = auth(client, login)
    content = b64encode(b64decode(PNG).ljust(6 * 1024 * 1024, b"0")).decode()
    payment = dict(projectId=project, creatorName="收款人", amount="18.25", currency="USD", method="Wise",
                   payeeName="收款人", payeeInfo="收款资料", requestId=str(uuid4()), attachment={"name":"invoice.png","content":content})
    result = client.post(PATH + "/create", headers=headers, json=payment)
    assert result.status_code == 200
    link = f"{PATH}/{result.json()['data']}/file/cooperation"
    downloaded = client.get(link, headers=headers)
    assert downloaded.status_code == 200
    assert downloaded.json()["data"]["content"] == content
    raw = client.get(link + "?binary=true", headers=headers)
    assert raw.content == b64decode(content)
    assert raw.headers["content-type"] == "image/png"
    assert raw.headers["content-disposition"] == "attachment; filename*=UTF-8''invoice.png"
    assert raw.headers["cache-control"] == "no-store"
    assert raw.headers["x-content-type-options"] == "nosniff"
    assert client.get(link + "?binary=true").status_code == 401


def test_payment_lifecycle_shared_review_revisions_and_settlement(employee):
    client, db, uid, login = employee
    operator_id, operator_login = account(db, "operator")
    other_id, finance_login = account(db, "finance")
    _, second_login = account(db, "finance")
    _, outsider_login = account(db, "operator")
    project = payment_project(db, uid, "合作前")
    operator = auth(client,operator_login)
    finance = auth(client,finance_login)
    second = auth(client,second_login)
    outsider = auth(client,outsider_login)
    bd = auth(client,login)
    body = dict(projectId=project,creatorName="收款人",payeeName="收款人",amount="18.25",currency="USD",method="Wise",payeeInfo="验收账号 TEST-001\n验收银行")
    payload = dict(**body,requestId=str(uuid4()),attachment=SCREENSHOT)
    assert client.post(PATH+"/create",headers=bd,json=payload).status_code == 403
    assert client.post(PATH+"/create",headers=operator,json={**payload,"amount":"-1"}).status_code == 422
    created = client.post(PATH+"/create",headers=operator,json=payload)
    assert created.status_code == 200, created.text
    rid = created.json()["data"]
    assert client.post(PATH+"/create",headers=operator,json=payload).json()["data"] == rid
    item = PATH + "/" + str(rid)
    assert client.get(PATH+"/page?view=mine", headers=outsider).json()["data"]["total"] == 0
    assert client.get(PATH+"/page?view=all", headers=outsider).json()["data"]["list"][0]["id"] == rid
    assert client.get(item,headers=outsider).json()["data"]["payeeInfo"] == body["payeeInfo"]
    assert client.get(item,headers=operator).json()["data"]["payeeInfo"] == body["payeeInfo"]
    assert client.get(PATH+"/page?view=queue",headers=outsider).status_code == 403
    for headers in (finance,second):
        assert client.get(PATH+"/page?view=queue",headers=headers).json()["data"]["total"] == 1

    queue = PATH + "/page"
    assert client.get(queue, headers=finance, params={"view":"queue","method":"PayPal,Wise"}).json()["data"]["total"] == 1
    assert client.get(queue, headers=finance, params={"method":"Bank,PayPal"}).json()["data"]["total"] == 0

    def act(actor,action,version,**fields):
        return client.put(item+"/action",headers=actor,json={"requestId":str(uuid4()),"action":action,"version":version,**fields})

    role(db, other_id, "manager")
    db.execute(text("UPDATE iam_role SET data_scope=5 WHERE code='manager'"))
    assert act(finance,"withdraw",1).status_code == 404
    assert act(operator,"approve",1).status_code == 403
    assert act(finance,"return",1,reason=" ").status_code == 422
    assert act(finance,"return",1,reason="请核对金额").status_code == 200
    assert act(second,"approve",1).status_code == 409
    assert act(outsider,"resubmit",2,payment=body).status_code == 404
    assert client.get(item,headers=operator).json()["data"]["history"][-1]["note"] == "请核对金额"
    assert act(operator,"resubmit",2,payment={**body,"amount":"20.25","payeeInfo":"updated"}).status_code == 200
    assert act(second,"approve",3).status_code == 200
    assert act(operator,"withdraw",4).status_code == 200
    assert act(second,"pay",4,paidAt=datetime.now(timezone.utc).isoformat()).status_code == 409
    assert act(operator,"resubmit",5,payment={**body,"amount":"21.22"}).status_code == 200
    # 同时有运营及财务授权时允许处理本人单据。
    role(db,operator_id,"finance")
    assert act(operator,"approve",6).status_code == 200
    assert client.get(PAID,headers=operator).json()["data"]["total"] == 0
    payment = {"action":"pay","version":7,"requestId":str(uuid4()),"paidAt":datetime.now(timezone.utc).isoformat()}
    payment["receipt"] = {"name":"receipt.pdf","content":"JVBERi0xLjQK"}
    for _ in range(2):
        assert client.put(item+"/action",headers=operator,json=payment).status_code == 200
    assert act(operator,"withdraw",7).status_code == 409
    assert act(finance,"pay",7,paidAt=payment["paidAt"]).status_code == 409
    assert client.get(PATH+"/page?view=queue",headers=second).json()["data"]["total"] == 0
    assert client.get(PAID,headers=finance).json()["data"]["total"] == 1
    page = client.get(PAID,headers=operator).json()["data"]
    assert len(page["list"]) == 1 and page["list"][0]["requestId"] == rid
    assert page["list"][0]["hasReceipt"] is True
    assert client.get(item+"/file/receipt",headers=operator).json()["data"]["content"] == payment["receipt"]["content"]
    assert client.get(SUMMARY,headers=operator).json()["data"]["byCurrency"][0]["total"] == "21.22"
    detail = client.get(item,headers=operator).json()["data"]
    assert detail["state"] == "paid" and detail["paidAt"] and detail["payeeInfo"] == body["payeeInfo"]
    assert client.get(item,headers=outsider).json()["data"] == detail
    assert client.get(item+"/file/receipt",headers=outsider).json()["data"] == {**payment["receipt"], "type": "application/pdf"}
    pdf = client.get(item + "/file/receipt?binary=true", headers=outsider)
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content == b64decode(payment["receipt"]["content"])
    db.execute(text("""DELETE FROM iam_role_menu WHERE role_id=(SELECT id FROM iam_role WHERE code='operator')
                       AND menu_id=(SELECT id FROM iam_menu WHERE permission='finance:paid:query')"""))
    for url in (PATH+"/page?view=all", PAID, item, item+"/file/receipt", item+"/file/receipt?binary=true"):
        assert client.get(url, headers=outsider).status_code == 403
    assert "payeeInfo" not in page["list"][0]
    assert all("payeeInfo" not in h["snapshot"] for h in detail["history"] if h["snapshot"])
    assert [h["snapshot"]["amount"] for h in detail["history"] if h["snapshot"]] == ["18.25","20.25","21.22"]
    assert db.scalar(text("SELECT recorded_by FROM finance_paid_payment WHERE application_no=:n"),{"n":detail["applicationNo"]}) == operator_id
    assert db.scalars(text("SELECT actor_id FROM finance_request_event WHERE request_id=:id ORDER BY id DESC LIMIT 2"),{"id":rid}).all() == [operator_id,operator_id]


def test_form_requires_project_members_valid_days_and_screenshot_and_keeps_history(employee):
    client, db, uid, login = employee
    owner = auth(client, login)
    _, operator_login = account(db, "operator")
    applicant = auth(client, operator_login)
    _, manager_login = account(db, "manager")
    manager = auth(client, manager_login)
    project = payment_project(db, uid, "春季", ("Mia", "Ava"))
    other = payment_project(db, uid, "秋季", ("Mia", "Ella"))
    options = PATH+"/project-creators"
    assert client.get(options, params={"projectId":project}, headers=owner).status_code == 403
    assert client.get(options, params={"projectId":project}, headers=applicant).json()["data"] == ["Mia", "Ava"]
    assert client.get(options, params={"projectId":other}, headers=applicant).json()["data"] == ["Mia", "Ella"]
    body = dict(projectId=project, creatorName="Mia", payeeName="Ava", amount="38.00", currency="USD",
                method="Bank", payeeInfo="示例信息", cooperationDate="2026-10-09", cooperationCompletedDate="2026-10-19")
    payload = {**body, "requestId":str(uuid4()), "attachment":SCREENSHOT}

    for changes, message in [
        ({"creatorName":"Ella"}, "当前项目"),
        ({"payeeName":"Ella"}, "当前项目"),
        ({"payeeName":" "}, "收款人"),
        ({"cooperationCompletedDate":"2026-10-08"}, "不能早于"),
        ({"cooperationDate":"2026-02-30"}, "有效"),
        ({"cooperationDate":"2026-10"}, "有效"),
        ({"attachment":{"name":"not.png","content":"iVBORw0KGgo="}}, "图片"),
        ({"attachment":{"name":"file.pdf","content":"JVBERi0xLjQK"}}, "图片"),
        ({"attachment":None}, "请上传"),
    ]:
        response = client.post(PATH+"/create", headers=applicant, json={**payload, **changes})
        assert response.status_code == 422 and message in response.json()["msg"]
    missing = client.post(PATH+"/create", headers=applicant, json={**body, "requestId":str(uuid4())})
    assert missing.status_code == 422 and "请上传" in missing.json()["msg"]
    rid = client.post(PATH+"/create", headers=applicant, json=payload).json()["data"]
    assert rid and client.post(PATH+"/create", headers=applicant, json=payload).json()["data"] == rid
    path = f"{PATH}/{rid}"

    def act(actor, action, version, **fields):
        return client.put(path+"/action", headers=actor, json={
            "requestId":str(uuid4()), "version":version, "action":action, **fields})

    def assert_dates(row):
        assert row["cooperationDate"] == "2026-10-09"
        assert row["cooperationCompletedDate"] == "2026-10-19"
        assert row["creatorName"] == "Mia" and row["payeeName"] == "Ava"

    assert_dates(client.get(PATH+"/page", headers=applicant).json()["data"]["list"][0])
    assert act(applicant, "withdraw", 1).status_code == 200
    for changes in ({"projectId":other,"payeeName":"Ella"}, {"creatorName":"Ava"}, {"payeeName":"Ella"}):
        assert act(applicant, "resubmit", 2, payment={**body,**changes}).status_code == 422
    assert act(applicant, "resubmit", 2, payment=body).status_code == 200
    assert client.get(path+"/file/cooperation",headers=applicant).json()["data"]["content"] == PNG
    assert act(manager, "return", 3, reason="请补充").status_code == 200
    replacement = {**SCREENSHOT, "name":"更新.png"}
    assert act(applicant, "resubmit", 4, payment={**body, "attachment":replacement}).status_code == 200
    directory = client.get("/admin-api/project/page?name=春季", headers=owner).json()["data"]
    link = directory["list"][0]["creators"][1]["membershipId"]
    assert client.delete(f"/admin-api/project/{project}/creators/{link}", headers=owner).status_code == 200
    assert client.post(PATH+"/create", headers=applicant, json={**payload,"requestId":str(uuid4())}).status_code == 422
    assert act(manager, "approve", 5).status_code == 200
    paid_at = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
    assert act(manager, "pay", 6, paidAt=paid_at).status_code == 200
    assert_dates(client.get(PAID,headers=manager).json()["data"]["list"][0])
    detail = client.get(path, headers=manager).json()["data"]
    assert_dates(detail)
    assert_dates(detail["history"][0]["snapshot"])
    assert detail["files"] == [{"name":"更新.png","purpose":"cooperation","type":"image/png"}]
    assert detail["paidAt"] and detail["cooperationMonth"] == ""
    assert client.get(options, params={"projectId":project}, headers=applicant).json()["data"] == ["Mia"]
