from uuid import uuid4

from sqlalchemy import text
from test_finance_and_reset import account, auth, role

PATH = "/admin-api/project"


def test_project_creation_retry_visibility_and_filter(employee):
    client,db,uid,login = employee
    headers = auth(client,login)
    body = {"name":"  June launch  ","requestId":str(uuid4())}
    created = client.post(PATH+"/create",headers=headers,json=body)
    assert created.status_code == 200
    assert client.post(PATH+"/create",headers=headers,json=body).json() == created.json()
    assert client.post(PATH+"/create",headers=headers,json={**body,"name":"different"}).status_code == 409
    assert client.post(PATH+"/create",headers=headers,json={**body,"name":" "}).status_code == 422
    uid2,login2 = account(db,"pm")
    second = auth(client,login2)
    duplicate = client.post(PATH+"/create",headers=second,json={"name":"June launch","requestId":str(uuid4())})
    assert duplicate.status_code == 409
    assert duplicate.json()["msg"] == "项目名称已存在，请使用其他名称"
    assert client.get(PATH+"/page", headers=second).json()["data"]["list"][0]["id"] == created.json()["data"]
    first = client.get(PATH+"/page",headers=headers,params={"name":"JUNE"}).json()["data"]
    assert first["total"] == 1 and first["list"][0]["name"] == "June launch"
    assert first["list"][0]["code"].startswith("JM-")
    role(db,uid2,"manager")
    assert client.get(PATH+"/page",headers=second).json()["data"]["total"] == 1
    _, finance_login = account(db,"finance")
    finance = auth(client,finance_login)
    assert client.get(PATH+"/page",headers=finance).status_code == 403
    assert client.post(PATH+"/create",headers=finance,json=body).status_code == 403


def test_project_creator_reuse_search_membership_and_audit(employee):
    client, db, _, login = employee
    owner = auth(client, login)
    _, colleague = account(db, "pm")
    editor = auth(client, colleague)
    _, admin = account(db, "manager")
    manager = auth(client, admin)
    _, operator = account(db, "operator")
    viewer = auth(client, operator)

    def page(name="", **query):
        return client.get(PATH+"/page", params={"name":name, **query}, headers=editor).json()["data"]

    first = {"name":"夏季项目", "requestId":str(uuid4()), "creatorNames":["  Zoë ", "Mia", "Zoe\u0308"]}
    pid = client.post(PATH+"/create", headers=owner, json=first).json()["data"]
    assert page()["list"][0]["canDelete"] is False
    assert client.delete(PATH+"/delete", headers=owner, params={"id":pid}).status_code == 409
    bad = {"name":"无效", "requestId":str(uuid4()), "creatorNames":["有效", " "]}
    assert client.post(PATH+"/create", headers=owner, json=bad).status_code == 422
    assert page()["total"] == 1
    changed = {**first, "creatorNames":["Mia"]}
    assert client.post(PATH+"/create", headers=owner, json=changed).status_code == 409
    second = {"name":"秋季项目", "requestId":str(uuid4()), "creatorNames":[]}
    other_id = client.post(PATH+"/create", headers=editor, json=second).json()["data"]

    url = f"{PATH}/{pid}/creators"
    data = {"creatorNames":[" Kim ", "Mia", "Kim"]}
    assert client.post(url, headers=viewer, json=data).status_code == 403
    assert client.post(url, headers={**editor, "Origin":"https://other.test"}, json=data).status_code == 403
    assert client.post(url, headers=editor, json={"creatorNames":[]}).status_code == 422
    assert client.post(url, headers=editor, json=data).json()["data"] == 1
    assert client.post(url, headers=editor, json=data).json()["data"] == 0
    assert client.post(f"{PATH}/{other_id}/creators", headers=owner, json=data).json()["data"] == 2
    assert db.scalar(text("SELECT count(*) FROM finance_creator")) == 3
    assert page(" kIM ", pageSize=1)["total"] == 2
    assert page("Zoe\u0308")["total"] == 1
    fields = page("mia", pageNo=2, pageSize=1)["list"][0]
    assert [c["name"] for c in fields["creators"]] == ["Zoë", "Mia", "Kim"]
    mia = fields["creators"][1]
    assert mia["otherProjects"] == ["秋季项目"]
    assert client.get(PATH+"/creators?name=mi", headers=viewer).status_code == 403
    found = client.get(PATH+"/creators?name=mi", headers=editor).json()["data"]
    assert found[0]["name"] == "Mia" and set(found[0]["projects"]) == {"夏季项目", "秋季项目"}

    membership = mia["membershipId"]
    removal = f"{url}/{membership}"
    assert client.delete(f"{PATH}/{other_id}/creators/{membership}", headers=editor).status_code == 409
    assert client.delete(removal, headers=viewer).status_code == 403
    assert client.delete(removal, headers=editor).status_code == 200
    assert page("mia")["total"] == 1 and page("mia")["list"][0]["id"] == other_id
    # A creation retry must not recreate the removed association.
    assert client.post(PATH+"/create", headers=owner, json=first).json()["data"] == pid
    assert page("mia")["total"] == 1
    assert client.post(url, headers=editor, json=data).json()["data"] == 1
    assert client.delete(removal, headers=editor).status_code == 409
    assert page("mia")["total"] == 2
    assert client.delete(PATH+"/delete", headers=editor, params={"id":pid}).status_code == 403

    log = "/admin-api/system/operate-log"
    events = client.get(log+"/page?module=project", headers=manager).json()["data"]["list"]
    assert len(events) == 9
    assert len({(e["moduleCode"], e["id"]) for e in events}) == len(events)
    event = next(e for e in events if e["actionName"] == "移出达人")
    assert event["userEmail"] == colleague["email"] and event["module"] == "项目管理"
    detail = client.get(log+"/get", headers=manager, params={"module":event["moduleCode"], "id":event["id"]})
    assert detail.json()["data"]["changes"] == "移出达人「夏季项目 · Mia」。"


def test_deleted_project_and_revoked_creator_grant_cannot_be_edited(employee):
    client, db, uid, login = employee
    headers = auth(client, login)
    pid = client.post(PATH+"/create", headers=headers, json={"name":"测试", "requestId":str(uuid4())}).json()["data"]
    url = f"{PATH}/{pid}/creators"
    assert client.delete(f"{PATH}/delete?id={pid}", headers=headers).status_code == 200
    assert client.post(url, headers=headers, json={"creatorNames":["Mia"]}).status_code == 404
    assert client.delete(url+"/1", headers=headers).status_code == 404
    pid = client.post(PATH+"/create", headers=headers, json={
        "name":"测试", "requestId":str(uuid4()), "creatorNames":["Mia"]}).json()["data"]
    db.execute(text("""DELETE FROM iam_role_menu WHERE role_id=(SELECT id FROM iam_role WHERE code='bd')
                       AND menu_id=(SELECT id FROM iam_menu WHERE permission='project:create')"""))
    row = client.get(PATH+"/page", headers=headers).json()["data"]["list"][0]
    assert row["creators"][0]["name"] == "Mia"
    url = f"{PATH}/{pid}/creators"
    assert client.post(url, headers=headers, json={"creatorNames":["Kim"]}).status_code == 403
    assert client.delete(url+"/"+str(row["creators"][0]["membershipId"]), headers=headers).status_code == 403
