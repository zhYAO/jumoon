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
    assert client.get(PAID, headers=headers, params={"projectId": pid}).status_code == 404
    for index, (person, currency, amount) in enumerate([(uid,'USD','10.10'),(other,'USD','20.20'),(uid,'EUR','3.00')]):
        db.execute(text("""INSERT INTO finance_paid_payment(application_no,project_id,creator_name,
            applicant_id,recorded_by,currency,amount,method,paid_at)
            VALUES (:no,:pid,'达人',:person,:person,:currency,:amount,'PayPal','2026-12-01T00:00:00Z')"""),
            {"no": uuid4().hex, "pid": pid, "person": person, "currency": currency, "amount": amount})
    query = {"projectId":pid,"currency":"USD"}
    page = client.get(PAID, headers=headers, params=query).json()["data"]
    assert page["total"] == 1 and page["list"][0]["amount"] == '10.10'
    role(db, uid, "manager")
    totals = client.get(SUMMARY, headers=headers, params=query).json()["data"]
    assert totals["total"] == "30.30" and totals["count"] == 2
    assert totals["months"] == [{"name":"2026-12","amount":"30.30"}]
    assert totals["methods"] == [{"name":"PayPal","amount":"30.30"}]
    assert client.get(SUMMARY, headers=headers, params={**query,"currency":"EUR"}).json()["data"]["total"] == '3.00'
    assert client.get(PAID, headers=headers, params={**query,"keyword":"无此记录"}).json()["data"]["total"] == 0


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

def test_operator_scope_stays_personal_when_combined_with_another_role(employee):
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
    assert client.get(PAID, headers=headers, params={"projectId":project}).status_code == 404
    role(db, uid, "bd")
    assert client.get(PAID, headers=headers, params={"projectId":project}).json()["data"]["total"] == 1
