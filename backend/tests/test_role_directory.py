import pytest
from sqlalchemy import text

from test_finance_and_reset import AUTH, auth, role

BASE = "/admin-api/system/role"


@pytest.mark.parametrize("code", ["manager", "super_admin"])
def test_read_role_directory_and_grants(employee, code):
    client, db, uid, login = employee
    role(db, uid, code)
    headers = auth(client, login)
    def page(**query):
        return client.get(BASE+"/page", headers=headers, params=query).json()["data"]
    def detail(role_id):
        return client.get(BASE+"/get", headers=headers, params={"id": role_id}).json()["data"]
    all_roles = page()
    assert all_roles["total"] == 6 and len(page(pageNo=2, pageSize=4)["list"]) == 2
    assert page(name="管理员", code="MAN", type=1, status=0)["total"] == 1
    assert page(code="executive")["total"] == page(type=2)["total"] == 0
    ids = {r["code"]: r["id"] for r in all_roles["list"]}
    operator = detail(ids["operator"])
    assert operator["dataScope"] == 3 and operator["paymentScope"] == 5
    for admin in ("super_admin", "manager"):
        assert "system:role:query" in {g["permission"] for g in detail(ids[admin])["grants"]}
    dept = db.scalar(text("INSERT INTO iam_dept(name) VALUES ('验收部门') RETURNING id"))
    db.execute(text("UPDATE iam_role SET data_scope=2 WHERE id=:id"), {"id": ids["pm"]})
    db.execute(text("INSERT INTO iam_role_dept VALUES (:role,:dept)"), {"role": ids["pm"], "dept": dept})
    assert detail(ids["pm"])["departments"] == ["验收部门"]
    db.execute(text("UPDATE iam_role SET enabled=false WHERE id=:id"), {"id": ids["pm"]})
    assert detail(ids["pm"])["grants"] == [] and page(status=1)["list"][0]["code"] == "pm"
    assert client.get(BASE+"/get", headers=headers, params={"id":9999999}).status_code == 404


def test_non_manager_cannot_query_roles_or_reopen_detail(employee):
    client, db, uid, login = employee
    headers = auth(client, login)
    db.execute(text("""INSERT INTO iam_role_menu SELECT r.id,m.id FROM iam_role r CROSS JOIN iam_menu m
                       WHERE r.code='bd' AND m.permission='system:role:query'"""))
    role(db, uid, "manager")
    row = client.get(BASE+"/page",headers=headers).json()["data"]["list"][0]
    db.execute(text("""DELETE FROM iam_user_role WHERE user_id=:u AND role_id=(SELECT id FROM iam_role WHERE code='manager')"""), {"u":uid})
    assert "system:role:query" not in client.get(AUTH+"/get-permission-info",headers=headers).json()["data"]["permissions"]
    for path,params in [("/page",{}),("/get",{"id":row["id"]})]:
        assert client.get(BASE+path,headers=headers,params=params).status_code == 403
