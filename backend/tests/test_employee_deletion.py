from sqlalchemy import text
from test_finance_and_reset import AUTH, PAID, account, auth, role


def test_delete_preserves_references_and_revokes_all_sessions(employee):
    client, db, uid, login = employee
    target, target_login = account(db, "operator")
    super_id, _ = account(db, "super_admin")
    sessions = [auth(client, target_login) for _ in range(2)]
    headers = auth(client, login)
    project = db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES ('已归档项目',:u) RETURNING id"),{"u":target})
    db.execute(text("""INSERT INTO finance_paid_payment(application_no,project_id,creator_name,applicant_id,recorded_by,currency,amount,method,paid_at)
        VALUES ('KEEP-1',:p,'达人',:u,:u,'USD',10,'Wise',now())"""),{"p":project,"u":target})

    def delete(id):
        return client.delete("/admin-api/system/user/delete",headers=headers,params={"id":id})

    assert delete(target).status_code == 403
    role(db, uid, "manager")
    assert delete(uid).status_code == 403 and delete(super_id).status_code == 403
    db.execute(text("UPDATE iam_role SET data_scope=5 WHERE code IN ('bd','manager')"))
    assert delete(target).status_code == 404
    db.execute(text("UPDATE iam_role SET data_scope=1 WHERE code='manager'"))
    assert delete(target).status_code == 200
    assert delete(target).status_code == 404
    assert client.put("/admin-api/system/user/update-status",headers=headers,json={"id":target,"status":0}).status_code == 404
    page=client.get("/admin-api/system/user/page",headers=headers,params={"email":target_login["email"]}).json()["data"]
    assert page["total"] == 0
    for session in sessions:
        assert client.get(AUTH+"/get-permission-info",headers=session).status_code == 401
    assert client.post(AUTH+"/login",json=target_login).status_code == 401
    assert client.get(PAID,headers=headers,params={"projectId":project}).json()["data"]["total"] == 1
    assert db.scalar(text("SELECT owner_id FROM finance_project WHERE id=:p"),{"p":project}) == target
    logs=client.get("/admin-api/system/operate-log/page",headers=headers,params={"actionName":"删除用户"}).json()["data"]
    assert logs["total"] == 1 and logs["list"][0]["target"] == target_login["email"]
