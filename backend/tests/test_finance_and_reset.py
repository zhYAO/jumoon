from uuid import uuid4

from sqlalchemy import text

from app.iam.sessions import hasher

AUTH = "/admin-api/system/auth"
SUMMARY = "/admin-api/finance/summary"
PAID = "/admin-api/finance/paid-page"
RESET = "/admin-api/system/user/update-password"


def auth(client, credentials):
    response = client.post(AUTH + "/login", json=credentials)
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["data"]["accessToken"]}


def role(db, uid, code):
    db.execute(text("""INSERT INTO iam_user_role SELECT :uid,id FROM iam_role WHERE code=:code
                       ON CONFLICT DO NOTHING"""), {"uid": uid, "code": code})


def account(db, code):
    credentials = {"email": uuid4().hex+"@example.test", "password": uuid4().hex}
    uid = db.scalar(text("""INSERT INTO iam_user(email,nickname,password_hash,must_change_password)
        VALUES (:email,'验收',:hash,false) RETURNING id"""),
        {"email": credentials["email"], "hash": hasher.hash(credentials["password"])})
    role(db, uid, code)
    return uid, credentials


def test_finance_project_currency_and_record_visibility(employee):
    client, db, uid, credentials = employee
    headers = auth(client, credentials)
    assert client.get(SUMMARY, headers=headers).status_code == 403
    other, _ = account(db, "bd")
    pid = db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES ('项目',:uid) RETURNING id"), {"uid": other})
    assert client.get(PAID, headers=headers, params={"projectId": pid}).json()["data"]["total"] == 0
    for index, (person, currency, amount) in enumerate([(uid,'USD','10.10'),(other,'USD','20.20'),(uid,'EUR','3.00')]):
        db.execute(text("""INSERT INTO finance_paid_payment(application_no,project_id,creator_name,
            applicant_id,recorded_by,currency,amount,method,paid_at)
            VALUES (:no,:pid,'达人',:person,:person,:currency,:amount,'PayPal','2026-12-01T00:00:00Z')"""),
            {"no": uuid4().hex, "pid": pid, "person": person, "currency": currency, "amount": amount})
    query = {"projectId":pid,"currency":"USD"}
    page = client.get(PAID, headers=headers, params=query).json()["data"]
    assert page["total"] == 2 and {r["amount"] for r in page["list"]} == {"10.10", "20.20"}
    role(db, uid, "manager")
    totals = client.get(SUMMARY, headers=headers, params=query).json()["data"]
    assert totals["total"] == "30.30" and totals["count"] == 2
    assert totals["months"] == [{"name":"2026-12","amount":"30.30"}]
    assert totals["methods"] == [{"name":"PayPal","amount":"30.30","count":2}]
    assert client.get(SUMMARY, headers=headers, params={**query,"currency":"EUR"}).json()["data"]["total"] == '3.00'
    assert client.get(PAID, headers=headers, params={**query,"keyword":"无此记录"}).json()["data"]["total"] == 0


def test_finance_overview_keeps_currencies_and_visible_records_separate(employee):
    client, db, uid, credentials = employee
    role(db, uid, "finance")
    headers = auth(client, credentials)
    other, _ = account(db, "operator")

    def project(name):
        return db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES (:name,:uid) RETURNING id"),
                         {"name": name, "uid": other})

    first = project("项目一")
    second = project("项目二")
    empty = project("空项目")
    fixtures = [
        ("OVERVIEW-1", first, uid, "USD", "0.10", "Bank", "2026-10-31T15:59:59Z"),
        ("OVERVIEW-2", second, uid, "USD", "0.20", "Wise", "2026-10-31T16:00:00Z"),
        ("OVERVIEW-3", second, uid, "JPY", "90071992547409.93", "Bank", "2026-10-31T16:00:00Z"),
        ("OVERVIEW-4", first, other, "CNY", "50.00", "Bank", "2026-10-31T16:00:00Z"),
    ]
    db.execute(text("""INSERT INTO finance_paid_payment(application_no,project_id,creator_name,
        applicant_id,recorded_by,currency,amount,method,paid_at)
        VALUES (:number,:project,'验收收款人',:person,:person,:currency,:amount,:method,:paid_at)"""),
        [dict(zip(("number", "project", "person", "currency", "amount", "method", "paid_at"), row))
         for row in fixtures])

    def read(path, **params):
        response = client.get(path, headers=headers, params=params)
        assert response.status_code == 200, response.text
        return response.json()["data"]

    query = {"projectId": "all", "currency": "all"}
    overview = read(SUMMARY)
    assert overview == read(SUMMARY, **query)
    assert (overview["projectId"], overview["currency"], overview["currencies"]) == ("all", "all", ["USD", "JPY"])
    assert read(SUMMARY, projectId=empty)["currencies"] == []
    assert read(SUMMARY, projectId=first)["currencies"] == ["USD"]
    assert read(SUMMARY, projectId=second, currency="JPY")["currencies"] == ["USD", "JPY"]
    assert (overview["total"], overview["count"], overview["months"], overview["methods"]) == ("0.00", 3, [], [])
    jpy, usd = overview["byCurrency"]
    assert jpy == {
        "currency": "JPY", "total": "90071992547409.93", "count": 1,
        "months": [{"name": "2026-11", "amount": "90071992547409.93"}],
        "methods": [{"name": "Bank", "amount": "90071992547409.93", "count": 1}],
    }
    assert usd == {
        "currency": "USD", "total": "0.30", "count": 2,
        "months": [{"name": "2026-10", "amount": "0.10"}, {"name": "2026-11", "amount": "0.20"}],
        "methods": [{"name": "Bank", "amount": "0.10", "count": 1}, {"name": "Wise", "amount": "0.20", "count": 1}],
    }
    assert read(SUMMARY, projectId="all", currency="USD")["total"] == "0.30"
    assert read(SUMMARY, projectId=first, currency="all")["byCurrency"] == [
        {**usd, "total": "0.10", "count": 1, "months": usd["months"][:1], "methods": usd["methods"][:1]}
    ]
    assert read(SUMMARY, projectId=empty, currency="all")["byCurrency"] == []

    page = read(PAID)
    assert page == read(PAID, **query)
    assert (page["total"], page["methods"]) == (4, ["Bank", "Wise"])
    assert page["currencies"] == ["CNY", "JPY", "USD"]
    assert [(r["applicationNo"], r["projectId"], r["currency"], r["amount"]) for r in page["list"]] == [
        ("OVERVIEW-4", first, "CNY", "50.00"), ("OVERVIEW-3", second, "JPY", "90071992547409.93"), ("OVERVIEW-2", second, "USD", "0.20"),
        ("OVERVIEW-1", first, "USD", "0.10"),
    ]
    assert read(PAID, **query, paidOn="2026-11-01", method="Wise", keyword="overview")["total"] == 1
    assert read(PAID, **query, keyword="OVERVIEW-1 验收收款人")["total"] == 0
    assert read(PAID, **query, pageNo=2)["list"] == []
    for invalid in ({"projectId": 0}, {"projectId": "anything"}, {"currency": "usd"}):
        assert client.get(SUMMARY, headers=headers, params=invalid).status_code == 422
    assert client.get(SUMMARY, headers=headers, params={**query, "currency": "CNY"}).status_code == 404

    role(db, uid, "manager")
    assert read(SUMMARY, **query)["currencies"] == ["USD", "JPY", "CNY"]
    assert read(PAID, **query)["total"] == 4


def test_finance_overview_beijing_year_boundary_leap_day_and_gaps(employee):
    client, db, uid, credentials = employee
    role(db, uid, "finance")
    headers = auth(client, credentials)
    pid = db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES ('跨年',:uid) RETURNING id"), {"uid": uid})
    payments = [
        ("2023-12-31T15:59:59Z", "0.01", "2023-12-31"),
        ("2023-12-31T16:00:00Z", "1.00", "2024-01-01"),
        ("2024-02-29T15:59:59Z", "2.00", "2024-02-29"),
        ("2024-02-29T16:00:00Z", "3.00", "2024-03-01"),
        ("2025-12-31T16:00:00Z", "4.00", "2026-01-01"),
    ]
    db.execute(text("""INSERT INTO finance_paid_payment(application_no,project_id,creator_name,
        applicant_id,recorded_by,currency,amount,method,paid_at)
        VALUES (:no,:pid,'达人',:uid,:uid,'EUR',:amount,'Bank',:paid_at)"""),
        [{"no": uuid4().hex, "uid": uid, "pid": pid, "amount": amount, "paid_at": paid_at}
         for paid_at, amount, _ in payments])
    query = {"projectId": pid, "currency": "EUR"}
    summary = client.get(SUMMARY, headers=headers, params=query).json()["data"]
    assert (summary["total"], summary["count"]) == ("10.01", 5)
    assert summary["months"] == [{"name": day[:7], "amount": amount} for _, amount, day in payments]
    for _, amount, day in payments:
        page = client.get(PAID, headers=headers, params={**query, "paidOn": day}).json()["data"]
        assert page["total"] == 1 and page["list"][0]["amount"] == amount


def test_protected_password_reset_revokes_sessions(employee):
    client, db, uid, credentials = employee
    target, login = account(db, "bd")
    old = auth(client, login)
    actor = auth(client, credentials)
    payload = {"id": target, "password": uuid4().hex}
    assert client.put(RESET, headers=actor, json=payload).status_code == 403
    role(db, uid, "manager")
    assert client.put(RESET, headers=actor, json={**payload,"id":uid}).status_code == 403
    db.execute(text("UPDATE iam_role SET data_scope=5 WHERE code='manager'"))
    assert client.put(RESET, headers=actor, json=payload).status_code == 404
    db.execute(text("UPDATE iam_role SET data_scope=1 WHERE code='manager'"))
    super_id, _ = account(db, "super_admin")
    assert client.put(RESET, headers=actor, json={**payload,"id":super_id}).status_code == 403
    assert client.put(RESET, headers=actor, json={**payload,"password":"123"}).status_code == 422
    assert client.put(RESET, headers=actor, json=payload).status_code == 200
    assert client.get(AUTH+"/get-permission-info",headers=old).status_code == 401
    assert client.post(AUTH+"/login",json=login).status_code == 401
    new = client.post(AUTH+"/login",json={**login,"password":payload["password"]}).json()["data"]
    assert new["mustChangePassword"] is True

def test_payment_read_is_shared_independent_of_role_scope(employee):
    client, db, uid, credentials = employee
    dept = db.scalar(text("INSERT INTO iam_dept(name) VALUES ('同部门') RETURNING id"))
    colleague, _ = account(db, "bd")
    db.execute(text("UPDATE iam_user SET dept_id=:d WHERE id IN (:a,:b)"), {"d":dept,"a":uid,"b":colleague})
    db.execute(text("""UPDATE iam_user_role SET role_id=(SELECT id FROM iam_role WHERE code='operator')
                       WHERE user_id=:uid"""), {"uid":uid})
    role(db, uid, "pm")
    project = db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES ('第三方项目',:u) RETURNING id"), {"u":colleague})
    db.execute(text("""INSERT INTO finance_paid_payment(application_no,project_id,creator_name,applicant_id,
        recorded_by,currency,amount,method,paid_at)
        VALUES (:no,:p,'达人',:u,:u,'USD',100,'PayPal',now())"""), {"no":uuid4().hex,"p":project,"u":colleague})
    headers = auth(client, credentials)
    assert client.get(PAID, headers=headers, params={"projectId":project}).json()["data"]["total"] == 1
    role(db, uid, "bd")
    assert client.get(PAID, headers=headers, params={"projectId":project}).json()["data"]["total"] == 1


def test_disable_from_directory_protects_accounts_and_revokes_all_sessions(employee):
    client, db, uid, login = employee
    target, target_login = account(db, "operator")
    actor = auth(client, login)
    first = auth(client, target_login)
    second = auth(client, target_login)
    path = "/admin-api/system/user/update-status"
    data = {"id": target, "status": 1}
    assert client.put(path, headers=actor, json=data).status_code == 403
    role(db, uid, "manager")
    assert client.put(path, headers=actor, json={**data,"id":uid}).status_code == 403
    super_id, super_login = account(db, "super_admin")
    assert client.put(path, headers=actor, json={**data,"id":super_id}).status_code == 403
    for invalid in (-1, 2, True, "1"):
        assert client.put(path, headers=actor, json={**data,"status":invalid}).status_code == 422
    assert client.put(path, headers={**actor, "Origin":"https://other.test"}, json=data).status_code == 403
    db.execute(text("UPDATE iam_role SET data_scope=5 WHERE code='manager'"))
    assert client.put(path, headers=actor, json=data).status_code == 404
    assert client.get(AUTH+"/get-permission-info", headers=first).status_code == 200
    db.execute(text("UPDATE iam_role SET data_scope=1 WHERE code='manager'"))
    for _ in range(2):
        assert client.put(path, headers=actor, json=data).status_code == 200
    for session in (first, second):
        assert client.get(AUTH+"/get-permission-info", headers=session).status_code == 401
    assert client.post(AUTH+"/refresh-token").status_code == 401
    assert client.post(AUTH+"/login", json=target_login).status_code == 403
    query = {"email":target_login["email"],"status":1}
    page = client.get("/admin-api/system/user/page", params=query, headers=actor).json()["data"]
    assert page["total"] == 1 and page["list"][0]["roleNames"]
    # The unique super administrator may disable another ordinary employee.
    super_admin = auth(client, super_login)
    assert client.put(path, headers=super_admin, json={**data,"id":uid}).status_code == 200
    assert client.get(AUTH+"/get-permission-info", headers=actor).status_code == 401


def test_reenable_preserves_revocations_and_requires_fresh_login(employee):
    client, db, uid, credentials = employee
    actor = auth(client, credentials)
    target, login = account(db, "operator")
    old = auth(client, login)
    path = "/admin-api/system/user/update-status"
    enable = {"id": target, "status": 0}
    assert client.put(path, headers=actor, json=enable).status_code == 403
    role(db, uid, "manager")
    assert client.put(path, headers=actor, json={**enable, "status": 1}).status_code == 200
    db.execute(text("UPDATE iam_role SET data_scope=5 WHERE code='manager'"))
    assert client.put(path, headers=actor, json=enable).status_code == 404
    assert client.post(AUTH+"/login", json=login).status_code == 403
    db.execute(text("UPDATE iam_role SET data_scope=1 WHERE code='manager'"))
    super_id, _ = account(db, "super_admin")
    for protected in (uid, super_id):
        assert client.put(path, headers=actor, json={**enable, "id": protected}).status_code == 403
    assert client.put(path, headers=actor, json=enable).status_code == 200
    assert client.get(AUTH+"/get-permission-info", headers=old).status_code == 401
    assert client.post(AUTH+"/refresh-token").status_code == 401
    fresh = auth(client, login)
    assert client.put(path, headers=actor, json=enable).status_code == 200
    info = client.get(AUTH+"/get-permission-info", headers=fresh).json()["data"]
    assert info["roles"] == ["operator"]
    assert client.get(PAID, headers=fresh).status_code == 200
    assert client.get(SUMMARY, headers=fresh).status_code == 403


def test_reenable_keeps_first_password_change_requirement(employee):
    client, db, uid, credentials = employee
    role(db, uid, "manager")
    actor = auth(client, credentials)
    target, login = account(db, "bd")
    db.execute(text("UPDATE iam_user SET enabled=false, must_change_password=true WHERE id=:id"), {"id":target})
    response = client.put("/admin-api/system/user/update-status", headers=actor, json={"id":target, "status":0})
    assert response.status_code == 200
    result = client.post(AUTH+"/login", json=login).json()["data"]
    assert result["mustChangePassword"] is True
    assert client.get(PAID, headers={"Authorization":"Bearer "+result["accessToken"]}).status_code == 403


def test_profile_changes_preserve_session_and_validate_fields(employee):
    client, db, uid, credentials = employee
    actor = auth(client, credentials)
    target, login = account(db, "operator")
    old_session = auth(client, login)
    path = "/admin-api/system/user/update"
    def save(**fields):
        return client.put(path, headers=actor, json={"id":target, **fields})
    def row():
        page = client.get("/admin-api/system/user/page", headers=actor, params={"email":login["email"]})
        return page.json()["data"]["list"][0]
    assert save(nickname="测试").status_code == 403
    role(db, uid, "manager")
    assert save(nickname="  新昵称 ", remark="备注").status_code == 200
    assert (row()["nickname"], row()["remark"], row()["canEditProfile"]) == ("新昵称", "备注", True)
    for invalid in ({}, {"nickname":"  "}, {"nickname":"名"*129}, {"nickname":None},
                    {"remark":"字"*501}, {"email":"another@example.test"}, {"roleIds":[]}, {"status":None}):
        assert save(**invalid).status_code == 422
    assert save(nickname="再改名").status_code == 200 and row()["remark"] == "备注"
    assert save(remark=None).status_code == 200 and row()["remark"] is None
    assert client.get(AUTH+"/get-permission-info",headers=old_session).json()["data"]["user"]["nickname"] == "再改名"
    assert save(nickname="停用后", status=1).status_code == 200
    assert row()["status"] == 1 and row()["nickname"] == "停用后"
    assert client.get(AUTH+"/get-permission-info",headers=old_session).status_code == 401


def test_profile_scope_self_and_unique_super(employee):
    client, db, uid, credentials = employee
    role(db, uid, "manager")
    actor = auth(client, credentials)
    super_id, super_login = account(db, "super_admin")
    path = "/admin-api/system/user/update"
    def save(headers, target, **changes):
        return client.put(path, headers=headers, json={"id":target, **changes})
    super_actor = auth(client, super_login)
    assert save(super_actor, super_id, nickname="超管本人", remark="内部备注").status_code == 200
    assert save(actor, super_id, nickname="他人改超管").status_code == 403
    rows = client.get("/admin-api/system/user/page", headers=actor, params={"email":super_login["email"]}).json()["data"]["list"]
    assert not rows[0]["canEditProfile"] and rows[0]["remark"] is None
    assert save(super_actor, super_id, nickname="不应保存", status=1).status_code == 403
    assert client.get(AUTH+"/get-permission-info",headers=super_actor).json()["data"]["user"]["nickname"] == "超管本人"
    db.execute(text("UPDATE iam_role SET data_scope=2 WHERE code='manager'"))
    other, _ = account(db, "bd")
    assert save(actor, other, remark="越权").status_code == 404
    assert save(actor, uid, nickname="本人").status_code == 200
    rows = client.get("/admin-api/system/user/page",headers=actor).json()["data"]["list"]
    assert [r["id"] for r in rows] == [uid]
    assert rows[0]["canEditProfile"] and rows[0]["managementProtected"]
    assert save(actor, uid, remark="拒绝整次修改", status=0).status_code == 403


def test_change_roles_in_existing_session(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    actor = auth(client, login)
    target, target_login = account(db, "operator")
    session = auth(client, target_login)
    ids = dict(db.execute(text("SELECT code,id FROM iam_role")).all())
    path = "/admin-api/system/user/update"
    def save(selected, original):
        return client.put(path, headers=actor, json={"id": target, "roleIds": selected, "originalRoleIds": original})
    initial = [ids["operator"]]
    combined = initial + [ids["manager"]]
    assert client.get(SUMMARY, headers=session).status_code == 403
    assert save(combined, initial).status_code == 200
    assert save(combined, initial).status_code == 200
    assert client.get(SUMMARY, headers=session).status_code == 200
    assert save([ids["finance"]], initial).status_code == 409
    assert save(initial, combined).status_code == 200
    info = client.get(AUTH+"/get-permission-info", headers=session).json()["data"]
    assert info["roles"] == ["operator"]
    assert client.get(SUMMARY, headers=session).status_code == 403


def test_role_assignment_boundaries_and_rollback(employee):
    client, db, uid, login = employee
    actor = auth(client, login)
    target, target_login = account(db, "operator")
    super_id, super_login = account(db, "super_admin")
    ids = dict(db.execute(text("SELECT code,id FROM iam_role")).all())
    path = "/admin-api/system/user/update"
    def save(person, roles, headers=actor):
        return client.put(path, headers=headers, json={"id": person, "roleIds": roles, "nickname": "禁止写入"})
    assert save(target, [ids["finance"]]).status_code == 403
    role(db, uid, "manager")
    assert save(uid, [ids["manager"]]).status_code == 403
    assert save(super_id, [ids["manager"]]).status_code == 403
    assert save(super_id, [ids["manager"]], auth(client, super_login)).status_code == 403
    db.execute(text("UPDATE iam_role SET enabled=false WHERE code='finance'"))
    for selected, status in [([], 422), (None, 422), ([ids["pm"]]*2, 422), ([ids["finance"]], 400),
                             ([99999999], 400), ([ids["super_admin"]], 403)]:
        assert save(target, selected).status_code == status
    db.execute(text("UPDATE iam_role SET data_scope=5 WHERE code='manager'"))
    assert save(target, [ids["manager"]]).status_code == 404
    initial = auth(client, target_login)
    info = client.get(AUTH+"/get-permission-info", headers=initial).json()["data"]
    assert info["roles"] == ["operator"] and info["user"]["nickname"] == "验收"
