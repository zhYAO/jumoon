from datetime import timedelta
from uuid import uuid4

from sqlalchemy import text
import pytest

from payment_fixtures import SCREENSHOT, legacy_workbook, payment_project
from test_finance_and_reset import AUTH, account, auth, role

LOG = "/admin-api/system/operate-log"
UPDATE = "/admin-api/system/user/update"
REQUESTS = "/admin-api/finance/requests"
IMPORT_CONFIRM = "/admin-api/finance/excel/confirm"


@pytest.mark.parametrize("code", ["manager", "super_admin"])
def test_managerial_roles_see_all_events(employee, code):
    client, db, uid, login = employee
    role(db, uid, code)
    headers = auth(client, login)
    target, _ = account(db, "operator")
    actor, credentials = account(db, "manager")
    other = auth(client, credentials)
    db.execute(text("UPDATE iam_role SET data_scope=5 WHERE code=:code"), {"code": code})
    # Both the actor and target may be outside the reader's employee directory scope.
    event_id = db.scalar(text("""INSERT INTO iam_operation_log(actor_id,target_id,action) VALUES (:a,:t,'system:user:update')
                                 RETURNING id"""), {"a": actor, "t": target})
    assert "system:operate-log:query" in client.get(AUTH+"/get-permission-info",headers=headers).json()["data"]["permissions"]
    assert client.get(LOG+"/page", headers=headers, params={"userEmail": credentials["email"]}).json()["data"]["total"] == 1
    result = client.get(LOG+"/get", headers=headers, params={"id": event_id}).json()["data"]
    assert result["nicknameFromProfile"] and result["userNickname"] == "验收"
    assert result["changes"] is None and "userIp" not in result and result["resultCode"] == 0
    assert client.get(LOG+"/get", headers=other, params={"id": 999999999}).status_code == 404


def test_audit_redaction_filters_and_revocation(employee):
    client, db, uid, login = employee
    headers = auth(client, login)
    target, target_login = account(db, "operator")
    db.execute(text("""INSERT INTO iam_role_menu SELECT r.id,m.id FROM iam_role r CROSS JOIN iam_menu m
                        WHERE r.code='bd' AND m.permission='system:operate-log:query'"""))
    for path, params in [(LOG+"/page", {}), (LOG+"/get", {"id": 1})]:
        assert client.get(path, params=params, headers=headers).status_code == 403
    assert "system:operate-log:query" not in client.get(AUTH+"/get-permission-info",headers=headers).json()["data"]["permissions"]
    role(db, uid, "manager")
    ids = dict(db.execute(text("SELECT code,id FROM iam_role")).all())
    assert client.put(UPDATE, headers=headers, json={"id":target,"roleIds":[ids["operator"],ids["finance"]]}).status_code == 200
    assert client.put(UPDATE, headers=headers, json={"id":target,"roleIds":[ids["pm"]],"originalRoleIds":[ids["operator"]]}).status_code == 409
    secret = "discard-from-log"
    assert client.put("/admin-api/system/user/update-password", headers=headers, json={"id":target,"password":secret}).status_code == 200
    def page(**params):
        return client.get(LOG+"/page", headers=headers, params=params).json()["data"]
    assert page(userEmail=login["email"], success=True)["total"] == 2
    assert page(userEmail=login["email"], success=False)["total"] == 1
    assert page(userEmail=target_login["email"])["total"] == 0
    assert page(beginTime="2000-01-01T00:00:00Z", endTime="2000-01-02T00:00:00Z")["total"] == 0
    assert client.get(LOG+"/page", headers=headers, params={"beginTime":"2000-01-01T00:00:00Z"}).status_code == 422
    db.execute(text("UPDATE iam_user SET nickname='改名后' WHERE id=:id"), {"id": uid})
    assert all(row["userNickname"] == "验收员工" and not row["nicknameFromProfile"] for row in page()["list"])
    rows = page(pageSize=1, pageNo=2)
    assert rows["total"] == 3 and len(rows["list"]) == 1
    for row in page()["list"]:
        detail = client.get(LOG+"/get", headers=headers, params={"id":row["id"]})
        assert "userIp" not in row and "userIp" not in detail.json()["data"]
        assert secret not in detail.text and detail.json()["data"]["target"] == target_login["email"]
        if row["actionName"] == "调整员工角色" and row["resultCode"] == 0:
            assert "运营" in detail.json()["data"]["changes"] and "财务" in detail.json()["data"]["changes"]
    db.execute(text("DELETE FROM iam_user_role WHERE user_id=:uid AND role_id=:rid"), {"uid":uid,"rid":ids["manager"]})
    assert client.get(LOG+"/get",headers=headers,params={"id":row["id"]}).status_code == 403


def test_nickname_history_with_renamed_or_missing_actor(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    headers = auth(client, login)
    target, _ = account(db, "operator")
    for nickname in ["早班管理员", "晚班管理员"]:
        db.execute(text("UPDATE iam_user SET nickname=:name WHERE id=:id"), {"name": nickname, "id": uid})
        assert client.put(UPDATE, headers=headers, json={"id": target, "remark": nickname}).status_code == 200
    db.execute(text("""INSERT INTO iam_operation_log(actor_id,target_id,action)
                       VALUES (999999999,:target,'system:user:update')"""), {"target": target})
    rows = client.get(LOG+"/page", headers=headers).json()["data"]["list"]
    assert [r["userNickname"] for r in rows if r["userEmail"] == login["email"]] == ["晚班管理员", "早班管理员"]
    missing = next(r for r in rows if r["userEmail"] == "员工 #999999999")
    assert missing["userNickname"] is None and not missing["nicknameFromProfile"]
    early = client.get(LOG+"/page", headers=headers, params={"actor": " 早班 "}).json()["data"]
    assert early == {"total": 1, "list": [r for r in rows if r["userNickname"] == "早班管理员"]}
    assert client.get(LOG+"/page", headers=headers, params={"actor": "不存在"}).json()["data"]["total"] == 0


def test_payment_lifecycle_appears_in_operation_log_without_private_payloads(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    manager = auth(client, login)
    _, operator_login = account(db, "operator")
    _, finance_login = account(db, "finance")
    operator = auth(client, operator_login)
    finance = auth(client, finance_login)
    name = "付款审计验收项目"
    project = payment_project(db, uid, name, ("验收收款人",))
    payment = {"projectId": project, "creatorName": "验收收款人", "payeeName": "验收收款人", "amount": "12.30", "currency": "USD",
               "method": "Bank", "payeeInfo": "PRIVATE-ACCOUNT-AUDIT", "remark": "PRIVATE-SNAPSHOT-AUDIT"}
    creation = {**payment, "attachment": SCREENSHOT, "requestId": str(uuid4())}
    response = client.post(REQUESTS + "/create", headers=operator, json=creation)
    assert response.status_code == 200, response.text
    request_id = response.json()["data"]
    assert client.post(REQUESTS + "/create", headers=operator, json=creation).json()["data"] == request_id
    path = f"{REQUESTS}/{request_id}"
    number = client.get(path, headers=operator).json()["data"]["applicationNo"]

    def action(headers, action_name, version, **fields):
        payload = {"requestId": str(uuid4()), "action": action_name, "version": version, **fields}
        return client.put(path + "/action", headers=headers, json=payload)

    assert action(finance, "return", 1, reason="PRIVATE-RETURN-AUDIT").status_code == 200
    assert action(operator, "resubmit", 2, payment=payment).status_code == 200
    assert action(finance, "approve", 3).status_code == 200
    assert action(finance, "approve", 3).status_code == 409
    paid_at = db.scalar(text("SELECT now()")) - timedelta(minutes=1)
    receipt = {"name": "PRIVATE-RECEIPT-AUDIT.pdf", "content": "JVBERi0xLjQK"}
    assert action(finance, "pay", 4, paidAt=paid_at.isoformat(), receipt=receipt).status_code == 200

    def page(**params):
        response = client.get(LOG + "/page", headers=manager, params=params)
        assert response.status_code == 200, response.text
        return response.json()["data"]

    expected_actions = ["登记付款", "通过审核", "修改并重提", "退回补充", "提交付款申请"]
    history = page(module="payment")
    assert history["total"] == 5
    assert [row["actionName"] for row in history["list"]] == expected_actions
    assert all((row["moduleCode"], row["module"], row["resultCode"], row["target"]) ==
               ("payment", "付款管理", 0, number) for row in history["list"])
    assert page(module="payment", userEmail=finance_login["email"])["total"] == 3
    assert page(actor=finance_login["email"].upper(), includePayment=True, includeProject=True)["total"] == 3
    assert page(module="payment", actor="验收", actionName="登记")["total"] == 1
    assert page(module="payment", actor="%", actionName="登记")["total"] == 0
    assert page(module="payment", actionName="批准")["total"] == 0
    assert page(module="payment", actionName="审核")["total"] == 1
    assert page(module="payment", success=False)["total"] == 0
    assert page(module="payment", pageNo=2, pageSize=2)["list"] == history["list"][2:4]

    log_id = history["list"][0]["id"]
    target = db.scalar(text("SELECT applicant_id FROM finance_request WHERE id=:id"), {"id": request_id})
    db.execute(text("""
        INSERT INTO iam_operation_log(id,actor_id,target_id,action) VALUES (:id,:actor,:target,'system:user:update')
    """), {"id": log_id, "actor": uid, "target": target})
    assert page(includePayment=True)["total"] == 6
    assert page()["total"] == 1
    for module in ("system", "user"):
        assert page(module=module, includePayment=True)["total"] == 1
    legacy = client.get(LOG + "/get", headers=manager, params={"id": log_id}).json()["data"]
    assert (legacy["moduleCode"], legacy["target"]) == ("user", operator_login["email"])

    secrets = ["PRIVATE-ACCOUNT-AUDIT", "PRIVATE-SNAPSHOT-AUDIT", "PRIVATE-RETURN-AUDIT", receipt["name"], receipt["content"]]
    for row in history["list"]:
        response = client.get(LOG + "/get", headers=manager, params={"id": row["id"], "module": "payment"})
        assert response.status_code == 200, response.text
        assert not any(secret in response.text for secret in secrets)
        detail = response.json()["data"]
        assert detail["actionName"] == row["actionName"]
        assert detail["projectName"] == name and detail["target"] == number
        assert detail["userNickname"] == "验收" and detail["nicknameFromProfile"] and "userIp" not in detail
    assert client.get(LOG + "/page", headers=finance, params={"module": "payment"}).status_code == 403
    assert client.get(LOG + "/get", headers=finance, params={"id": log_id, "module": "payment"}).status_code == 403


def test_imported_payment_event_remains_available_in_historical_audit_queries(employee):
    client, db, uid, login = employee
    role(db, uid, "super_admin")
    admin = auth(client, login)
    _, finance_login = account(db, "finance")
    finance = auth(client, finance_login)
    project = "导入审计验收项目"
    payment_project(db, uid, project, ("验收收款人",))
    record = {"number": "AUDIT-IMPORT-1", "project": project, "applicant": login["email"],
              "creatorName": "验收收款人", "amount": "19.20", "currency": "USD", "method": "Wise",
              "state": "待审核", "payeeInfo": "PRIVATE-IMPORT-ACCOUNT"}
    file = legacy_workbook("PRIVATE-IMPORT-FILENAME", [record])
    payload = {"name": file["name"], "content": file["content"], "rows": [2]}
    for expected in ("pending", "skip"):
        confirmation = client.post(IMPORT_CONFIRM, headers=finance, json=payload)
        assert confirmation.status_code == 200, confirmation.text
        assert confirmation.json()["data"][0]["outcome"] == expected

    criteria = {"module": "payment", "userEmail": finance_login["email"], "actionName": "导入", "success": True}
    current = client.get(LOG + "/page", headers=admin, params=criteria).json()["data"]
    assert current["total"] == 1
    row = current["list"][0]
    assert (row["userEmail"], row["target"], row["actionName"]) == (
        finance_login["email"], record["number"], "导入付款明细表")
    earlier = db.scalar(text("SELECT now()")) - timedelta(days=8)
    db.execute(text("UPDATE finance_request_event SET created_at=:created WHERE id=:id"),
               {"created": earlier, "id": row["id"]})
    assert client.get(LOG + "/page", headers=admin, params=criteria).json()["data"]["total"] == 0
    date_range = {"beginTime": (earlier - timedelta(hours=1)).isoformat(),
                  "endTime": (earlier + timedelta(hours=1)).isoformat()}
    older = client.get(LOG + "/page", headers=admin, params={**criteria, **date_range}).json()["data"]
    assert older["total"] == 1 and older["list"][0]["id"] == row["id"]
    detail = client.get(LOG + "/get", headers=admin, params={"id": row["id"], "module": "payment"})
    assert detail.status_code == 200
    assert detail.json()["data"]["projectName"] == project
    assert record["payeeInfo"] not in detail.text and file["name"] not in detail.text


def test_project_creation_shows_once_in_combined_log_and_detail(employee):
    client, db, uid, login = employee
    creator = auth(client, login)
    _, admin_login = account(db, "manager")
    admin = auth(client, admin_login)
    data = {"name": "跨部门项目", "requestId": str(uuid4())}
    project = client.post("/admin-api/project/create", headers=creator, json=data).json()["data"]
    assert client.post("/admin-api/project/create", headers=creator, json=data).json()["data"] == project
    assert client.get(LOG+"/page", headers=creator, params={"module": "project"}).status_code == 403
    # Exclude imports that have no staff creation key.
    db.execute(text("INSERT INTO finance_project(name,owner_id) VALUES ('旧目录', :uid)"), {"uid": uid})
    combined = client.get(LOG+"/page", headers=admin, params={"includePayment": True, "includeProject": True}).json()["data"]
    assert combined["total"] == 1
    row = combined["list"][0]
    assert (row["moduleCode"], row["module"], row["actionName"]) == ("project", "项目管理", "新建项目")
    assert (row["id"], row["target"], row["userEmail"]) == (project, data["name"], login["email"])
    filtered = client.get(LOG+"/page", headers=admin, params={"module": "project", "actionName": "新建"}).json()["data"]
    assert filtered == combined
    detail = client.get(LOG+"/get", headers=admin, params={"module": "project", "id": project}).json()["data"]
    assert detail == {**row, "changes": "新建项目「跨部门项目」。"}
    assert "userIp" not in detail
