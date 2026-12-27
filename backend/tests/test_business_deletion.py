import base64
from datetime import datetime, timezone
from io import BytesIO
from itertools import product
from types import SimpleNamespace
from uuid import uuid4

import pytest
from openpyxl import load_workbook
from sqlalchemy import text

from app.iam.permissions import can_delete_payment
from app.projects import project
from payment_fixtures import SCREENSHOT, legacy_workbook
from test_finance_and_reset import PAID, SUMMARY, account, auth, role

PROJECT = "/admin-api/project"
PAY = "/admin-api/finance/requests"
EXCEL = "/admin-api/finance/excel"
LOG = "/admin-api/system/operate-log"


def test_row_deletion_flags_for_all_role_combinations_and_ownership():
    actor = SimpleNamespace(id=1)
    codes = ["bd", "pm", "operator", "finance", "manager", "super_admin"]
    for bits in product([False, True], repeat=len(codes)):
        roles = [code for code, enabled in zip(codes, bits, strict=True) if enabled]
        super_admin = "super_admin" in roles
        info = {"roles": roles, "isSuperAdmin": super_admin}
        for owner, state in product((1, 2), ("pending", "approved", "paid", "returned", "withdrawn")):
            expected = super_admin or (state != "paid" and (owner == actor.id or "manager" in roles))
            assert can_delete_payment(actor, info, owner, state) == expected, (roles, owner, state)
    for creator_count, payment_count in product((0, 1, 9), (0, 1, 2, 2048)):
        row = SimpleNamespace(id=1, name="项目", year=2025, creators=[{}] * creator_count, payment_count=payment_count)
        assert project(row)["canDelete"] == (creator_count == payment_count == 0)


@pytest.mark.parametrize("admin_role", ["manager", "super_admin"])
def test_project_deletion_checks_menu_and_preserves_audit(employee, admin_role):
    client, db, uid, login = employee
    owner = auth(client, login)
    _, colleague = account(db, "pm")
    other = auth(client, colleague)
    _, admin = account(db, admin_role)
    manager = auth(client, admin)
    payload = {"name": "原项目", "requestId": str(uuid4())}
    pid = client.post(PROJECT+"/create", json=payload, headers=owner).json()["data"]
    url = f"{PROJECT}/delete?id={pid}"
    for headers in (owner, other, manager):
        assert client.get(PROJECT+"/page", headers=headers).json()["data"]["list"][0]["canDelete"]
    assert client.delete(url, headers={**owner, "Origin": "https://other.test"}).status_code == 403
    assert client.delete(url, headers=other).status_code == 200
    assert client.delete(url, headers=manager).status_code == 404
    assert client.get(PROJECT+"/page", headers=manager).json()["data"]["total"] == 0
    for path in (PAY+"/page", PAID, SUMMARY):
        assert client.get(path, headers=manager).json()["data"]["projects"] == []
    assert client.post(PROJECT+"/create", json=payload, headers=owner).status_code == 409
    assert client.post(PAY+"/create", headers=manager, json=payment(pid)).status_code == 422
    sheet = legacy_workbook("导入", [{"number":"DELETED-1", "project":"原项目", "state":"待审核"}])
    upload = {k:sheet[k] for k in ("name", "content")}
    assert client.post(EXCEL+"/confirm", headers=manager, json={**upload,"rows":[2]}).json()["data"][0]["reason"] == "项目不存在"
    events = client.get(LOG+"/page?module=project", headers=manager).json()["data"]["list"]
    assert {e["actionName"] for e in events} == {"新建项目", "删除项目"}
    assert len({e["id"] for e in events}) == 2
    for event in events:
        assert event["userEmail"] == (colleague if event["actionName"] == "删除项目" else login)["email"]
        detail = client.get(LOG+"/get", headers=manager, params={"module":"project","id":event["id"]}).json()["data"]
        assert detail["changes"] == event["actionName"]+"「原项目」。"
    pid = client.post(PROJECT+"/create", headers=owner, json={**payload,"requestId":str(uuid4())}).json()["data"]
    assert client.post(f"{PROJECT}/{pid}/creators", headers=owner, json={"creatorNames": ["例子"]}).status_code == 200
    blocked = client.get(PROJECT+"/page", headers=manager).json()["data"]["list"][0]
    assert not blocked["canDelete"] and blocked["paymentCount"] == 0
    assert client.delete(f"{PROJECT}/delete?id={pid}", headers=manager).status_code == 409
    member = blocked["creators"][0]["membershipId"]
    assert client.delete(f"{PROJECT}/{pid}/creators/{member}", headers=owner).status_code == 200
    db.execute(text("DELETE FROM iam_user_role WHERE user_id=:uid"), {"uid": uid})
    role(db, uid, "operator")
    assert client.delete(f"{PROJECT}/delete?id={pid}", headers=owner).status_code == 403
    assert client.delete(f"{PROJECT}/delete?id={pid}", headers=manager).status_code == 200


def test_project_menu_alone_grants_deletion_and_is_rechecked_on_confirm(employee):
    client, db, _, login = employee
    owner = auth(client, login)
    _, colleague = account(db, "operator")
    viewer = auth(client, colleague)
    payload = {"name": "同事的空项目", "requestId": str(uuid4())}
    pid = client.post(PROJECT+"/create", json=payload, headers=owner).json()["data"]
    url = f"{PROJECT}/delete?id={pid}"
    assert client.get(PROJECT+"/page", headers=viewer).status_code == 403
    assert client.delete(url, headers=viewer).status_code == 403

    grant = text("""INSERT INTO iam_role_menu(role_id,menu_id)
                    SELECT r.id,m.id FROM iam_role r CROSS JOIN iam_menu m
                    WHERE r.code='operator' AND m.permission='project:query' RETURNING role_id,menu_id""")
    ids = db.execute(grant).mappings().one()
    assert client.get(PROJECT+"/page", headers=viewer).json()["data"]["list"][0]["canDelete"]
    assert client.post(PROJECT+"/create", json=payload, headers=viewer).status_code == 403
    db.execute(text("DELETE FROM iam_role_menu WHERE role_id=:role_id AND menu_id=:menu_id"), ids)
    assert client.delete(url, headers=viewer).status_code == 403
    db.execute(grant)
    assert client.delete(url, headers=viewer).status_code == 200


def payment(pid):
    return {"projectId":pid,"requestId":str(uuid4()),"creatorName":"测试","method":"Bank","amount":"12.34",
            "currency":"USD","payeeInfo":"合成数据","payeeName":"测试","attachment":SCREENSHOT}


def test_project_payment_count_and_delete_guard_include_legacy_payments(employee):
    client, db, uid, login = employee
    role(db, uid, "operator")
    headers = auth(client, login)
    pid = client.post(PROJECT+"/create", headers=headers, json={
        "name":"历史项目", "requestId":str(uuid4()), "creatorNames":["测试"],
    }).json()["data"]
    rid = client.post(PAY+"/create", headers=headers, json=payment(pid)).json()["data"]
    db.execute(text("""INSERT INTO finance_paid_payment(application_no,project_id,creator_name,applicant_id,
        recorded_by,currency,amount,method,paid_at) VALUES ('LEGACY',:pid,'旧达人',:uid,:uid,'USD',10,'Bank',now())"""),
        {"pid":pid, "uid":uid})
    row = client.get(PROJECT+"/page", headers=headers).json()["data"]["list"][0]
    assert len(row["creators"]) == 1 and row["paymentCount"] == 2 and not row["canDelete"]
    member = row["creators"][0]["membershipId"]
    assert client.delete(f"{PROJECT}/{pid}/creators/{member}", headers=headers).status_code == 200
    assert client.delete(f"{PAY}/{rid}?version=1", headers=headers).status_code == 200
    row = client.get(PROJECT+"/page", headers=headers).json()["data"]["list"][0]
    assert not row["creators"] and row["paymentCount"] == 1 and not row["canDelete"]
    assert client.delete(f"{PROJECT}/delete?id={pid}", headers=headers).status_code == 409


@pytest.mark.parametrize("state", ["pending", "approved", "withdrawn", "returned", "paid"])
def test_payment_deletion_across_states_and_project_guard(employee, state):
    client, db, uid, login = employee
    role(db, uid, "operator")
    owner = auth(client, login)
    _, other_login = account(db, "finance")
    other = auth(client, other_login)
    _, manager_login = account(db, "manager")
    manager = auth(client, manager_login)
    _, root_login = account(db, "super_admin")
    root = auth(client, root_login)
    pid = client.post(PROJECT+"/create", json={"name":"付款项目","creatorNames":["测试"],"requestId":str(uuid4())}, headers=owner).json()["data"]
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
        for headers in (owner, other, manager, root):
            item = client.get(PAID, headers=headers).json()["data"]["list"][0]
            assert item["canDelete"] is (headers is root)
        assert not client.get(PAY+"/page?view=mine", headers=owner).json()["data"]["list"][0]["canDelete"]
    if state == "withdrawn":
        assert action("withdraw", 1).status_code == 200
    if state == "returned":
        assert action("return", 1, reason="补资料").status_code == 200
    link = client.get(PROJECT+"/page", headers=owner).json()["data"]["list"][0]["creators"][0]["membershipId"]
    assert client.delete(f"{PROJECT}/{pid}/creators/{link}", headers=owner).status_code == 200
    project_url = f"{PROJECT}/delete?id={pid}"
    # Removing the final member does not make a project with a live payment deletable.
    for admin in (manager, root):
        project = client.get(PROJECT+"/page", headers=admin).json()["data"]["list"][0]
        assert not project["canDelete"] and project["paymentCount"] == 1
        assert client.delete(project_url, headers=admin).status_code == 409
    for headers, allowed in [(owner, state != "paid"), (other, False), (manager, state != "paid"), (root, True)]:
        row = client.get(PAY+"/page?view=all",headers=headers).json()["data"]["list"][0]
        assert row["state"] == state and row["canDelete"] is allowed
    version = row["version"]
    url = path+f"?version={version}"
    assert client.delete(url, headers=other).status_code == 403
    actor = manager if state in ("returned","approved") else owner
    if state == "paid":
        # A stale confirmation opened before settlement must not grant deletion after payment.
        for headers in (owner, manager):
            assert client.delete(url, headers=headers).status_code == 403
            assert client.delete(path+"?version=2", headers=headers).status_code == 403
        assert client.get(SUMMARY, headers=manager).json()["data"]["count"] == 1
        actor = root
    assert client.delete(path+f"?version={version+1}", headers=actor).status_code == 409
    assert client.delete(url, headers=actor).status_code == 200
    assert client.delete(url, headers=actor).status_code == 404
    assert client.get(path, headers=manager).status_code == 404
    assert client.get(path+"/file/cooperation", headers=manager).status_code == 404
    assert client.get(path+"/file/cooperation?binary=true", headers=manager).status_code == 404
    assert client.post(PAY+"/create", headers=owner, json=payload).status_code == 409
    assert action("approve", version).status_code == 404
    for query, headers in [("mine",owner),("all",manager),("queue",manager)]:
        assert client.get(PAY+"/page?view="+query,headers=headers).json()["data"]["total"] == 0
    assert client.get(PAID, headers=manager).json()["data"]["total"] == 0
    assert client.get(SUMMARY, headers=manager).json()["data"]["byCurrency"] == []
    assert client.get(SUMMARY, headers=manager).json()["data"]["currencies"] == []
    for view in ("paid","all"):
        file = client.get(EXCEL+"/export?view="+view,headers=manager).json()["data"]
        book = load_workbook(BytesIO(base64.b64decode(file["content"])))
        assert len(list(book.active.values)) == 1
        book.close()
    project = client.get(PROJECT+"/page", headers=owner).json()["data"]["list"][0]
    assert project["canDelete"] and project["paymentCount"] == 0
    assert client.delete(project_url, headers=owner).status_code == 200
    assert db.scalar(text("SELECT count(*) FROM finance_paid_payment")) == int(state == "paid")
    logs = client.get(LOG+"/page",params={"module":"payment","actionName":"删除"},headers=manager).json()["data"]
    assert logs["total"] == 1 and logs["list"][0]["target"] == row["applicationNo"]
    deleter = root_login if actor is root else manager_login if actor is manager else login
    assert logs["list"][0]["userEmail"] == deleter["email"]
