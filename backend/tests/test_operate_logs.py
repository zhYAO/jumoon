from sqlalchemy import text
import pytest

from test_finance_and_reset import AUTH, account, auth, role

LOG = "/admin-api/system/operate-log"
UPDATE = "/admin-api/system/user/update"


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
    assert result["changes"] is None and result["userIp"] is None and result["resultCode"] == 0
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
