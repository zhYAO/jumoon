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
