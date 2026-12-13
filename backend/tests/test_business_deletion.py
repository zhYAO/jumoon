import base64
from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4

import pytest
from openpyxl import load_workbook
from sqlalchemy import text

from app.payment_workbook import workbook
from test_finance_and_reset import PAID, SUMMARY, account, auth, role

PROJECT = "/admin-api/project"
PAY = "/admin-api/finance/requests"
EXCEL = "/admin-api/finance/excel"
LOG = "/admin-api/system/operate-log"


def test_project_deletion_checks_owner_and_menu_and_preserves_audit(employee):
    client, db, uid, login = employee
    owner = auth(client, login)
    _, colleague = account(db, "pm")
    other = auth(client, colleague)
    _, admin = account(db, "manager")
    manager = auth(client, admin)
    payload = {"name": "原项目", "requestId": str(uuid4())}
    pid = client.post(PROJECT+"/create", json=payload, headers=owner).json()["data"]
    url = f"{PROJECT}/delete?id={pid}"
    for headers, allowed in [(owner, True), (other, False), (manager, True)]:
        assert client.get(PROJECT+"/page", headers=headers).json()["data"]["list"][0]["canDelete"] is allowed
    assert client.delete(url, headers=other).status_code == 403
    assert client.delete(url, headers={**owner, "Origin": "https://other.test"}).status_code == 403
    assert client.delete(url, headers=owner).status_code == 200
    assert client.delete(url, headers=manager).status_code == 404
    assert client.get(PROJECT+"/page", headers=manager).json()["data"]["total"] == 0
    for path in (PAY+"/page", PAID, SUMMARY):
        assert client.get(path, headers=manager).json()["data"]["projects"] == []
    assert client.post(PROJECT+"/create", json=payload, headers=owner).status_code == 409
    assert client.post(PAY+"/create", headers=manager, json=payment(pid)).status_code == 422
    sheet = workbook("导入", [{"number":"DELETED-1", "project":"原项目", "state":"待审核"}])
    upload = {k:sheet[k] for k in ("name", "content")}
    assert client.post(EXCEL+"/confirm", headers=manager, json={**upload,"rows":[2]}).json()["data"][0]["reason"] == "项目不存在"
    events = client.get(LOG+"/page?module=project", headers=manager).json()["data"]["list"]
    assert {e["actionName"] for e in events} == {"新建项目", "删除项目"}
    assert len({e["id"] for e in events}) == 2
    for event in events:
        detail = client.get(LOG+"/get", headers=manager, params={"module":"project","id":event["id"]}).json()["data"]
        assert detail["changes"] == event["actionName"]+"「原项目」。"
    pid = client.post(PROJECT+"/create", headers=owner, json={**payload,"requestId":str(uuid4())}).json()["data"]
    db.execute(text("DELETE FROM iam_user_role WHERE user_id=:uid"), {"uid": uid})
    role(db, uid, "operator")
    assert client.delete(f"{PROJECT}/delete?id={pid}", headers=owner).status_code == 403
    assert client.delete(f"{PROJECT}/delete?id={pid}", headers=manager).status_code == 200


def payment(pid):
    return {"projectId":pid,"requestId":str(uuid4()),"creatorName":"测试","method":"Bank","amount":"12.34",
            "currency":"USD","payeeInfo":"合成数据","attachment":{"name":"test.pdf","content":"JVBERi0xLjQK"}}


@pytest.mark.parametrize("state", ["pending", "approved", "withdrawn", "returned", "paid"])
def test_payment_deletion_across_states_and_project_guard(employee, state):
    client, db, uid, login = employee
    role(db, uid, "operator")
    owner = auth(client, login)
    _, other_login = account(db, "finance")
    other = auth(client, other_login)
    _, manager_login = account(db, "manager")
    manager = auth(client, manager_login)
    pid = client.post(PROJECT+"/create", json={"name":"付款项目","requestId":str(uuid4())}, headers=owner).json()["data"]
    payload = payment(pid)
    rid = client.post(PAY+"/create", headers=owner, json=payload).json()["data"]
    path = f"{PAY}/{rid}"

    def action(name, version, **values):
        return client.put(path+"/action", headers=manager, json={"action":name,"version":version,
                          "requestId":str(uuid4()),**values})

    if state in ("approved","paid"):
        assert action("approve", 1).status_code == 200
    if state == "paid":
        assert action("pay", 2, paidAt=datetime.now(timezone.utc).isoformat()).status_code == 200
        assert client.get(SUMMARY, headers=manager).json()["data"]["count"] == 1
        assert client.get(PAID, headers=owner).json()["data"]["list"][0]["canDelete"]
        assert not client.get(PAID, headers=other).json()["data"]["list"][0]["canDelete"]
    if state == "withdrawn":
        assert action("withdraw", 1).status_code == 200
    if state == "returned":
        assert action("return", 1, reason="补资料").status_code == 200
    project_url = f"{PROJECT}/delete?id={pid}"
    assert client.delete(project_url, headers=manager).status_code == 409
    for headers, allowed in [(owner, True), (other, False), (manager, True)]:
        row = client.get(PAY+"/page?view=all",headers=headers).json()["data"]["list"][0]
        assert row["state"] == state and row["canDelete"] is allowed
    version = row["version"]
    url = path+f"?version={version}"
    assert client.delete(url, headers=other).status_code == 403
    assert client.delete(path+f"?version={version+1}", headers=manager).status_code == 409
    actor = manager if state in ("returned","approved") else owner
    assert client.delete(url, headers=actor).status_code == 200
    assert client.delete(url, headers=actor).status_code == 404
    assert client.get(path, headers=manager).status_code == 404
    assert client.get(path+"/file/cooperation", headers=manager).status_code == 404
    assert client.post(PAY+"/create", headers=owner, json=payload).status_code == 409
    assert action("approve", version).status_code == 404
    for query, headers in [("mine",owner),("all",manager),("queue",manager)]:
        assert client.get(PAY+"/page?view="+query,headers=headers).json()["data"]["total"] == 0
    assert client.get(PAID, headers=manager).json()["data"]["total"] == 0
    assert client.get(SUMMARY, headers=manager).json()["data"]["byCurrency"] == []
    for view in ("paid","all"):
        file = client.get(EXCEL+"/export?view="+view,headers=manager).json()["data"]
        book = load_workbook(BytesIO(base64.b64decode(file["content"])))
        assert len(list(book.active.values)) == 1
        book.close()
    assert client.delete(project_url, headers=owner).status_code == 200
    assert db.scalar(text("SELECT count(*) FROM finance_paid_payment")) == int(state == "paid")
    logs = client.get(LOG+"/page",params={"module":"payment","actionName":"删除"},headers=manager).json()["data"]
    assert logs["total"] == 1 and logs["list"][0]["target"] == row["applicationNo"]
    assert logs["list"][0]["userEmail"] == (manager_login if actor is manager else login)["email"]
