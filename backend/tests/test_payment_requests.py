import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from threading import Event
from types import SimpleNamespace
from hashlib import sha256
from io import BytesIO

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from app import payment_files
from app.db import engine
from app.iam.sessions import issue
from app.main import app
from app.payment_forms import Action, parse_payload, validation_message
from fastapi.exceptions import RequestValidationError
from app.payment_files import CHUNK, active_reader_ids, cleanup_superseded_files, inspect_file
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import text

from test_finance_and_reset import PAID, SUMMARY, account, auth, role

PATH = "/admin-api/finance/requests"


def multipart(payload):
    fields = dict(payload)
    parts = {name: fields.pop(name) for name in ("attachment","receipt") if name in fields}
    parts["payload"] = (None, json.dumps(fields))
    return parts


def test_payment_form_errors_identify_the_invalid_field(employee):
    client, db, uid, _ = employee
    _, manager_login = account(db, "manager")
    project = db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES ('凭证校验',:id) RETURNING id"), {"id":uid})
    headers = auth(client, manager_login)
    payment = dict(projectId=project, creatorName="收款人", amount="18.25", currency="USD",
                   method="Wise", payeeInfo="合成收款资料", requestId=str(uuid4()))
    invalid_png = ("receipt.png", b"text fixture")
    format_error = "文件内容须与扩展名一致，并使用 PNG、JPG 或 PDF"

    def assert_field_error(response, message):
        assert response.status_code == 422
        assert response.json() == {"code":422, "msg":message, "data":None}

    rejected = client.post(PATH+"/create", headers=headers, files=multipart({**payment,"attachment":invalid_png}))
    assert_field_error(rejected, "达人合作截图：" + format_error)
    created = client.post(PATH+"/create", headers=headers, files=multipart(payment))
    assert created.status_code == 200, created.text
    item = f"{PATH}/{created.json()['data']}"
    approved = {"action":"approve", "version":1, "requestId":str(uuid4())}
    assert client.put(item+"/action", headers=headers, files=multipart(approved)).status_code == 200
    rejected = client.put(item+"/action",headers=headers,files={
        **multipart(approved), "unexpected":("a.pdf",b"%PDF-1")})
    assert rejected.status_code == 422
    paid_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    settlement = {"action":"pay", "version":2, "requestId":str(uuid4())}
    for fields, message in (
        ({"paidAt":paid_at.isoformat(), "receipt":invalid_png}, "付款凭证：" + format_error),
        ({"paidAt":(paid_at + timedelta(days=1)).isoformat()}, "付款完成时间：不能晚于当前时间"),
        ({}, "付款完成时间：请选择日期和时间"),
    ):
        response = client.put(item+"/action", headers=headers, files=multipart({**settlement,**fields}))
        assert_field_error(response, message)
    assert client.get(item, headers=headers).json()["data"]["state"] == "approved"


def test_large_payment_attachment_roundtrip(employee):
    client, db, uid, _ = employee
    _, login = account(db, "manager")
    project = db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES ('附件验收',:id) RETURNING id"), {"id": uid})
    headers = auth(client, login)
    content = b"%PDF-" + b"0" * (6 * CHUNK)
    payment = dict(projectId=project, creatorName="收款人", amount="18.25", currency="USD", method="Wise",
                   payeeInfo="收款资料", requestId=str(uuid4()), attachment=("invoice.pdf",content))
    result = client.post(PATH + "/create", headers=headers, files=multipart(payment))
    assert result.status_code == 200
    rid = result.json()["data"]
    params = {"rid":rid}
    lookup = text("SELECT file_id FROM finance_request_file WHERE request_id=:rid")
    old_id = db.scalar(lookup,params)
    count = db.scalar(text("SELECT count(*) FROM finance_file_chunk"))
    assert client.post(PATH+"/create",headers=headers,files=multipart(payment)).json()["data"] == rid
    assert db.scalar(text("SELECT count(*) FROM finance_file_chunk")) == count
    body = {k:v for k,v in payment.items() if k not in ("requestId","attachment")}
    def act(action,version,**extra):
        return client.put(f"{PATH}/{rid}/action",headers=headers,
                          files=multipart(dict(requestId=str(uuid4()),action=action,version=version,**extra)))
    assert act("withdraw",1,receipt=("bad.pdf",content)).status_code == 422
    assert act("withdraw",1).status_code == 200
    assert act("resubmit",2,payment=body).status_code == 200
    assert db.scalar(lookup,params) == old_id
    link = f"{PATH}/{rid}/file/cooperation"
    downloaded = client.get(link, headers=headers)
    assert downloaded.status_code == 200
    assert downloaded.content == content
    assert downloaded.headers["content-length"] == str(len(content))
    assert act("withdraw",3).status_code == 200
    assert act("resubmit",4,payment=body,attachment=("new.pdf",b"%PDF-new")).status_code == 200
    assert db.scalar(lookup,params) != old_id
    assert db.scalar(text("SELECT superseded_at FROM finance_file WHERE id=:id"),{"id":old_id})
    assert client.get(link,headers=headers).content == b"%PDF-new"


def test_payment_lifecycle_shared_review_revisions_and_settlement(employee):
    client, db, uid, login = employee
    operator_id, operator_login = account(db, "operator")
    other_id, finance_login = account(db, "finance")
    _, second_login = account(db, "finance")
    _, outsider_login = account(db, "operator")
    project = db.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES ('合作前',:id) RETURNING id"), {"id":uid})
    operator = auth(client,operator_login)
    finance = auth(client,finance_login)
    second = auth(client,second_login)
    outsider = auth(client,outsider_login)
    bd = auth(client,login)
    body = dict(projectId=project,creatorName="收款人",amount="18.25",currency="USD",method="Wise",payeeInfo="验收账号 TEST-001\n验收银行")
    payload = dict(**body,requestId=str(uuid4()))
    assert client.post(PATH+"/create",headers=bd,files=multipart(payload)).status_code == 403
    assert client.post(PATH+"/create",headers=operator,files=multipart({**payload,"amount":"-1"})).status_code == 422
    created = client.post(PATH+"/create",headers=operator,files=multipart(payload))
    assert created.status_code == 200, created.text
    rid = created.json()["data"]
    assert client.post(PATH+"/create",headers=operator,files=multipart(payload)).json()["data"] == rid
    item = PATH + "/" + str(rid)
    assert client.get(item,headers=outsider).status_code == 404
    assert client.get(item,headers=operator).json()["data"]["payeeInfo"] == body["payeeInfo"]
    assert client.get(PATH+"/page?view=queue",headers=outsider).status_code == 403
    for headers in (finance,second):
        assert client.get(PATH+"/page?view=queue",headers=headers).json()["data"]["total"] == 1

    queue = PATH + "/page"
    assert client.get(queue, headers=finance, params={"view":"queue","method":"PayPal,Wise"}).json()["data"]["total"] == 1
    assert client.get(queue, headers=finance, params={"method":"Bank,PayPal"}).json()["data"]["total"] == 0

    def act(actor,action,version,**fields):
        return client.put(item+"/action",headers=actor,files=multipart({"requestId":str(uuid4()),"action":action,"version":version,**fields}))

    role(db, other_id, "manager")
    db.execute(text("UPDATE iam_role SET data_scope=5 WHERE code='manager'"))
    assert act(finance,"withdraw",1).status_code == 404
    assert act(operator,"approve",1).status_code == 403
    assert act(finance,"return",1,reason=" ").status_code == 422
    assert act(finance,"return",1,reason="请核对金额").status_code == 200
    assert act(second,"approve",1).status_code == 409
    assert act(outsider,"resubmit",2,payment=body).status_code == 404
    assert client.get(item,headers=operator).json()["data"]["history"][-1]["note"] == "请核对金额"
    assert act(operator,"resubmit",2,payment={**body,"amount":"20.25","payeeInfo":"updated"}).status_code == 200
    assert act(second,"approve",3).status_code == 200
    assert act(operator,"withdraw",4).status_code == 200
    assert act(second,"pay",4,paidAt=datetime.now(timezone.utc).isoformat()).status_code == 409
    assert act(operator,"resubmit",5,payment={**body,"amount":"21.22"}).status_code == 200
    # 同时有运营及财务授权时允许处理本人单据。
    role(db,operator_id,"finance")
    assert act(operator,"approve",6).status_code == 200
    assert client.get(PAID,headers=operator).json()["data"]["total"] == 0
    payment = {"action":"pay","version":7,"requestId":str(uuid4()),"paidAt":datetime.now(timezone.utc).isoformat()}
    payment["receipt"] = ("receipt.pdf", b"%PDF-1.4\n")
    for _ in range(2):
        assert client.put(item+"/action",headers=operator,files=multipart(payment)).status_code == 200
    assert act(operator,"withdraw",7).status_code == 409
    assert act(finance,"pay",7,paidAt=payment["paidAt"]).status_code == 409
    assert client.get(PATH+"/page?view=queue",headers=second).json()["data"]["total"] == 0
    assert client.get(PAID,headers=finance).json()["data"]["total"] == 0
    page = client.get(PAID,headers=operator).json()["data"]
    assert len(page["list"]) == 1 and page["list"][0]["requestId"] == rid
    assert page["list"][0]["hasReceipt"] is True
    assert client.get(item+"/file/receipt",headers=operator).content == payment["receipt"][1]
    assert client.get(SUMMARY,headers=operator).json()["data"]["total"] == "21.22"
    detail = client.get(item,headers=operator).json()["data"]
    assert detail["state"] == "paid" and detail["paidAt"] and detail["payeeInfo"] == body["payeeInfo"]
    assert client.get(item,headers=outsider).status_code == 404
    assert "payeeInfo" not in page["list"][0]
    assert all("payeeInfo" not in h["snapshot"] for h in detail["history"] if h["snapshot"])
    assert [h["snapshot"]["amount"] for h in detail["history"] if h["snapshot"]] == ["18.25","20.25","21.22"]
    assert db.scalar(text("SELECT recorded_by FROM finance_paid_payment WHERE application_no=:n"),{"n":detail["applicationNo"]}) == operator_id
    assert db.scalars(text("SELECT actor_id FROM finance_request_event WHERE request_id=:id ORDER BY id DESC LIMIT 2"),{"id":rid}).all() == [operator_id,operator_id]


def test_attachment_stream_limits():
    class ChunkReader(BytesIO):
        def read(self, size=-1):
            assert size == CHUNK
            return super().read(size)

    raw = b"%PDF-" + bytes(CHUNK * 2)
    def upload(content):
        return UploadFile(file=ChunkReader(content), filename="凭证.pdf")
    assert inspect_file(upload(raw),"付款凭证") == dict(filename="凭证.pdf",media_type="application/pdf",
        size_bytes=len(raw),sha256=sha256(raw).hexdigest())
    for content,code in ((b"",422), (bytes.fromhex("ffd8ff"),422), (raw + bytes(23*CHUNK),413)):
        with pytest.raises(HTTPException) as exc:
            inspect_file(upload(content),"付款凭证")
        assert exc.value.status_code == code


def test_native_multipart_limits():
    with TestClient(app) as client:
        for path,files,code in (
            (PATH+"/create", {"attachment":("a.pdf", bytes(26*CHUNK))}, 413),
            (PATH+"/1/action", {"payload":(None, "a" * (128*1024+1))}, 400),
            ("/admin-api/finance/excel/preview", {"file":("a.xlsx", bytes(16*CHUNK))}, 413),
        ):
            send = client.put if path.endswith("/action") else client.post
            response = send(path, files=files)
            assert response.status_code == code
            assert response.json()["code"] == code and response.json()["data"] is None
            assert not response.json()["msg"].isascii()


def test_concurrent_attachment_replacement(monkeypatch):
    origin = "https://staff.test"
    monkeypatch.setenv("APP_ORIGIN",origin)
    with engine.begin() as conn:
        uid,_ = account(conn,"manager")
        user = conn.execute(text("SELECT * FROM iam_user WHERE id=:id"),{"id":uid}).one()
        token = issue(conn,user)[0]["accessToken"]
        pid = conn.scalar(text("INSERT INTO finance_project(name,owner_id) VALUES (:name,:uid) RETURNING id"),
                          {"name":uuid4().hex,"uid":uid})
    headers = {"Authorization":"Bearer "+token,"Origin":origin,"X-Jumoon-CSRF":"1"}
    raw = b"%PDF-" + bytes(24*CHUNK-5)
    new = b"%PDF-replaced"
    file_ids = []
    rid = None
    try:
        with TestClient(app,base_url=origin,headers=headers) as client:
            fields = dict(projectId=pid, creatorName="附件", amount="1", currency="USD", method="Wise", payeeInfo="验收")
            result = client.post(PATH+"/create",files=multipart(dict(**fields,requestId=str(uuid4()),attachment=("old.pdf",raw))))
            assert result.status_code == 200, result.text
            rid = result.json()["data"]
            item = f"{PATH}/{rid}"
            def current_file():
                with engine.connect() as conn:
                    return conn.scalar(text("SELECT file_id FROM finance_request_file WHERE request_id=:id"),{"id":rid})
            old_id = current_file()
            file_ids.append(old_id)
            def act(action,version,**extra):
                return client.put(item+"/action",files=multipart(dict(requestId=str(uuid4()),action=action,version=version,**extra)))
            assert act("withdraw",1).status_code == 200
            paused, resume = Event(), Event()
            original = payment_files.open_database
            reads = 0
            @contextmanager
            def slow_read(request):
                nonlocal reads
                reads += 1
                if reads == 1:
                    assert engine.pool.checkedout() == 0
                if reads == 2:
                    paused.set()
                    assert resume.wait(15)
                with original(request) as db:
                    yield db
            monkeypatch.setattr(payment_files,"open_database",slow_read)
            link = item+"/file/cooperation"
            with ThreadPoolExecutor(1) as pool:
                downloading = pool.submit(client.get,link)
                try:
                    assert paused.wait(15)
                    assert old_id in active_reader_ids()
                    assert act("resubmit",2,payment=fields,attachment=("new.pdf",new)).status_code == 200
                    file_ids.append(current_file())
                    with Session(engine) as db:
                        db.execute(text("UPDATE finance_file SET superseded_at=now()-interval '2 hours' WHERE id=:id"),{"id":old_id})
                        cleanup_superseded_files(db)
                        assert db.scalar(text("SELECT id FROM finance_file WHERE id=:id"),{"id":old_id}) == old_id
                        db.commit()
                finally:
                    resume.set()
                response = downloading.result()
                assert response.status_code == 200 and sha256(response.content).digest() == sha256(raw).digest()
            assert old_id not in active_reader_ids()
            with Session(engine) as db:
                cleanup_superseded_files(db)
                assert db.scalar(text("SELECT id FROM finance_file WHERE id=:id"),{"id":old_id}) is None
                db.commit()
            assert sha256(client.get(link).content).digest() == sha256(new).digest()
    finally:
        with engine.begin() as conn:
            for table in ("finance_request_file","finance_request_event"):
                conn.execute(text(f"DELETE FROM {table} WHERE request_id=:id"),{"id":rid})
            conn.execute(text("DELETE FROM finance_file WHERE id=ANY(:ids)"),{"ids":file_ids})
            for table, key, identifier in (("finance_request","id",rid),("finance_project","id",pid),
                    ("iam_session","user_id",uid),("iam_user_role","user_id",uid),("iam_user","id",uid)):
                conn.execute(text(f"DELETE FROM {table} WHERE {key}=:id"),{"id":identifier})


@pytest.mark.parametrize(("extra","message"), [
    ({}, "付款完成时间：请选择日期和时间"),
    ({"paidAt":"invalid"}, "付款完成时间：日期或时间格式无效"),
    ({"paidAt":"2100-01-01T00:00:00Z"}, "付款完成时间：不能晚于当前时间"),
])
def test_payment_validation_paths(extra,message):
    raw = json.dumps(dict(action="pay",version=1,requestId=str(uuid4()),**extra))
    with pytest.raises(RequestValidationError) as exc:
        parse_payload(Action,raw)
    assert all(e["loc"][0]=="body" for e in exc.value.errors())
    assert validation_message(exc.value.errors()) == message


def test_unstarted_download_releases_reader():
    file = SimpleNamespace(id=17,chunk_count=2,filename="凭证.pdf",media_type="application/pdf",size_bytes=10)
    with ExitStack() as first, ExitStack() as second:
        response = payment_files.file_download(None,file,first)
        payment_files.file_download(None,file,second)
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "filename*=UTF-8''" in response.headers["content-disposition"]
        first.close()
        assert file.id in active_reader_ids()
    assert file.id not in active_reader_ids()


def test_download_dependency_closes_before_chunk_session(monkeypatch):
    from app import payment_requests
    from app.db import database

    sessions = []
    file = SimpleNamespace(id=23,chunk_count=2,filename="a.pdf",media_type="application/pdf",size_bytes=6)
    def provider():
        assert not sessions or sessions[-1] == "closed"
        sessions.append("open")
        def execute(sql, params):
            if "chunk_index" in str(sql):
                assert file.id in active_reader_ids()
                return SimpleNamespace(scalar_one=lambda: [b"%PDF-",b"1"][params["i"]])
            return SimpleNamespace(one_or_none=lambda:file)
        try:
            yield SimpleNamespace(execute=execute)
        finally:
            sessions.append("closed")
    monkeypatch.setitem(app.dependency_overrides,database,provider)
    monkeypatch.setattr(payment_requests,"reading_params",lambda *args:{})
    monkeypatch.setattr(payment_requests,"visible_record",lambda *args:None)
    with TestClient(app) as client:
        response = client.get(PATH+"/1/file/cooperation")
        assert response.status_code == 200 and response.content == b"%PDF-1"
    assert sessions == ["open","closed"] * 3
    assert file.id not in active_reader_ids()
