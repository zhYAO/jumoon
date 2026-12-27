"""The external workbook format. Fixtures contain only synthetic values."""
import base64
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
from urllib.parse import unquote
from zipfile import ZipFile

from openpyxl import load_workbook
from sqlalchemy import text

from app.payment_workbook import MIME, WorkbookFile, rows_from_upload, workbook
from payment_fixtures import legacy_workbook, payment_project
from test_finance_and_reset import SUMMARY, account, auth, role

PATH = "/admin-api/finance/excel/"
HEADERS = ("申请状态", "审批流程", "发起人", "红人支付", "红人国家", "付款金额", "付款-币种", "付款方式",
           "项目名称", "加急/正常", "红人付款信息", "审批节点", "备注", "付款截图(如有)", "当前处理人",
           "达人合作截图", "发起时间", "完成时间", "合作月份/完成月份", "日期")
ROW = dict(project="原表项目", applicant="原员工", creatorName="历史达人", country="US",
           state="paid", amount=Decimal("100.20"), currency="USD", method="PayPal",
           payeeInfo="收款人：收款乙\n测试资料", createdAt=datetime(2026, 1, 1, 12, 34, 56),
           completedAt=datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc))


def open_file(file):
    return load_workbook(BytesIO(base64.b64decode(file["content"])))


def as_file(book):
    stream = BytesIO()
    book.save(stream)
    book.close()
    return {"name": "导入.xlsx", "content": base64.b64encode(stream.getvalue()).decode()}


def test_sample_layout_bad_dimension_and_literal_attachment_links():
    book = open_file(workbook("样表", [ROW] * 5))
    sheet = book.active
    sheet["P2"] = '==HYPERLINK("https://example.test/attachment?a=1", "2 个附件")'
    sheet["N3"] = '=HYPERLINK("https://example.test/receipt", "1 个附件")'
    sheet["P4"] = '=HYPERLINK(A2,"1 个附件")'
    sheet["F5"] = "=6000+0"
    sheet["K6"] = '=HYPERLINK("https://example.test/", "1 个附件")'
    sheet["T2"] = "=TODAY()"
    sheet["T7"] = "忽略"
    # The source file advertises A1 despite containing thousands of cells.
    stream = BytesIO()
    with ZipFile(BytesIO(base64.b64decode(as_file(book)["content"]))) as original, ZipFile(stream, "w") as copy:
        for part in original.namelist():
            data = original.read(part)
            if part == "xl/worksheets/sheet1.xml":
                data = data.replace(b'ref="A1:T7"', b'ref="A1"')
            copy.writestr(part, data)
    name, rows = rows_from_upload(WorkbookFile(name="示例.xlsx", content=base64.b64encode(stream.getvalue()).decode()))
    assert name == "数据表" and [n for n, _, _ in rows] == [2, 3, 4, 5, 6]
    assert [formula for _, _, formula in rows] == [False, False, True, True, True]
    assert all("https:" not in str(row) for row in rows)


def test_template_uses_20_columns_dropdowns_and_beijing_time(employee):
    client, db, uid, login = employee
    role(db, uid, "finance")
    actor = auth(client, login)
    book = open_file(client.get(PATH + "template", headers=actor).json()["data"])
    assert book.sheetnames == ["数据表"] and list(book.active.values) == [HEADERS]
    assert [book.active.column_dimensions[k].width for k in "ABCDEFGHIJKLMNOPQRST"] == [19] * 20
    dropdowns = {str(rule.sqref): rule.formula1 for rule in book.active.data_validations.dataValidation}
    assert set(dropdowns) == {c + "2:" + c + "5001" for c in "ABGH"}
    assert "待付款" in dropdowns["A2:A5001"] and "支付宝" in dropdowns["H2:H5001"]
    assert "JPY" in dropdowns["G2:G5001"] and "MXN" in dropdowns["G2:G5001"]
    book.close()
    template = client.get(PATH + "template?binary=true", headers=actor)
    assert template.headers["content-type"] == MIME
    assert unquote(template.headers["content-disposition"]) == "attachment; filename*=UTF-8''付款明细表模板.xlsx"
    assert template.headers["cache-control"] == "no-store"
    with BytesIO(template.content) as stream:
        binary = load_workbook(stream)
        assert list(binary.active.values) == [HEADERS]
        binary.close()
    book = open_file(workbook("测试", [{**ROW, "creatorName": "=A1", "amount": Decimal("9876543210987654.32")}]))
    sheet = book.active
    assert sheet["D2"].data_type == "s" and sheet["F2"].value == "9876543210987654.32"
    assert sheet["A2"].value == "已通过" and sheet["B2"].value == "红人付款申请" and sheet["H2"].value == "Paypal"
    assert sheet["R2"].value == datetime(2026, 1, 2, 11, 4, 5)
    assert sheet["Q2"].number_format == sheet["R2"].number_format == "yyyy-MM-dd HH:mm"
    assert sheet["T2"].number_format == "yyyy-MM-dd"
    book.close()


def test_manual_matching_is_private_confirmed_editable_and_revalidated(employee):
    client, db, uid, login = employee
    role(db, uid, "finance")
    actor = auth(client, login)
    operator, credentials = account(db, "operator")
    other, second_login = account(db, "manager")
    outsider = auth(client, second_login)
    pid = payment_project(db, uid, "目标项目", ("历史达人",))
    second = payment_project(db, uid, "另一项目", ("历史达人",))
    file = workbook("原表", [ROW])
    assert client.get(PATH + "mapping-options", headers=auth(client, credentials)).status_code == 403
    options = client.get(PATH + "mapping-options", headers=actor).json()["data"]
    assert {p["value"] for p in options["projects"]} == {pid, second}
    assert all(set(item) == {"value", "label"} for item in options["employees"])

    def one(data, headers=actor, action="preview"):
        result = client.post(PATH + action, headers=headers, json=data)
        assert result.status_code == 200
        return result.json()["data"][0]

    unresolved = one(file)
    assert unresolved["unmatchedProject"] == "原表项目" and unresolved["unmatchedApplicant"] == "原员工"
    chosen = {**file, "projects": {"原表项目": pid}, "employees": {"原员工": operator}, "rows": [2]}
    assert one(chosen)["outcome"] == "paid"
    assert not db.scalar(text("SELECT count(*) FROM finance_import_match"))
    assert one({**chosen, "rows": []}, action="confirm")["outcome"] == "skip"
    assert not db.scalar(text("SELECT count(*) FROM finance_import_match"))
    saved = one(chosen, action="confirm")
    assert (saved["amount"], saved["currency"], saved["project"]) == ("100.20", "USD", "目标项目")
    assert one(file)["suggestedProject"] == pid and one(file)["suggestedApplicant"] == operator
    assert "suggestedProject" not in one(file, outsider)
    changed = {**chosen, "projects": {"原表项目": second}, "employees": {"原员工": other}}
    assert one(changed, action="confirm")["outcome"] == "skip"
    assert one(file)["suggestedProject"] == pid
    next_file = workbook("下一批", [{**ROW, "amount": 101}])
    assert one({**changed, **next_file}, action="confirm")["outcome"] == "paid"
    assert one(file)["suggestedProject"] == second and one(file)["suggestedApplicant"] == other
    assert db.scalar(text("SELECT count(*) FROM finance_import_match")) == 2
    db.execute(text("UPDATE iam_user SET enabled=false WHERE id=:uid"), {"uid": other})
    assert "suggestedApplicant" not in one(file)
    assert client.post(PATH + "confirm", headers=actor, json=changed).status_code == 422
    # Removing the project's last payment and then the project invalidates its
    # suggestion, even if a later upload has already been previewed.
    db.execute(text("UPDATE iam_user SET enabled=true WHERE id=:uid"), {"uid": other})
    db.execute(text("UPDATE finance_request SET deleted_at=now(),deleted_by=:u WHERE project_id=:p"),
               {"u": uid, "p": second})
    db.execute(text("UPDATE finance_project SET deleted_at=now(),deleted_by=:u WHERE id=:p"),
               {"u": uid, "p": second})
    stale = one(file)
    assert "suggestedProject" not in stale and stale["suggestedApplicant"] == other
    stale_upload = {**changed, **workbook("第三批", [{**ROW, "amount": 102}])}
    assert client.post(PATH + "confirm", headers=actor, json=stale_upload).status_code == 422
    assert one({**stale_upload, "projects": {"原表项目": pid}})["outcome"] == "paid"
    assert db.scalar(text("SELECT count(*) FROM finance_paid_payment")) == 2


def test_empty_payee_details_keep_distinct_legacy_recipient_and_skip_reimport(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    actor = auth(client, login)
    payment_project(db, uid, "原表项目", ("历史达人",))
    file = legacy_workbook("历史付款", [
        {**ROW, "number": f"历史-{i}", "state": "已付款", "paidAt": "2025-01-01 12:00",
         "amount": ROW["amount"] + i, "applicant": login["email"], "payeeName": payee, "payeeInfo": info}
        for i, (payee, info) in enumerate([("收款乙", ""), ("历史达人", "收款人：备注\n其他资料")])
    ])
    result = client.post(PATH + "confirm", headers=actor, json={**file, "rows": [2, 3]})
    assert [r["outcome"] for r in result.json()["data"]] == ["paid", "paid"]
    exported = client.get(PATH + "export?view=all", headers=actor).json()["data"]
    book = open_file(exported)
    assert {r[10] for r in list(book.active.values)[1:]} == {"收款人：收款乙\n", "收款人：历史达人\n收款人：备注\n其他资料"}
    book.close()
    preview = client.post(PATH + "preview", headers=actor, json=exported)
    assert [r["outcome"] for r in preview.json()["data"]] == ["skip", "skip"]
    repeat = client.post(PATH + "confirm", headers=actor, json={**exported, "rows": [2, 3]})
    assert [r["outcome"] for r in repeat.json()["data"]] == ["skip", "skip"]
    assert db.scalar(text("SELECT count(*) FROM finance_paid_payment")) == 2


def test_five_states_in_one_upload_roundtrip_with_numberless_rows(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    actor = auth(client, login)
    pid = payment_project(db, uid, "目标", ("历史达人",))
    row = {**ROW, "applicant": login["email"], "project": "目标"}
    states = ["paid", "pending", "approved", "returned", "withdrawn"]
    methods = ["支付宝", "wise", "Bank", "Zelle", "万里汇"]
    entries = [{**row, "state": state, "method": method, "period": "任意历史描述", "day": "任意日期",
                "stage": "审批" if state == "pending" else None, "handler": "原经办人" if state == "pending" else None}
               for state, method in zip(states, methods)]
    entries += [row, {**row, "amount": "999", "completedAt": None}, {**row, "state": "已删除"},
                {**row, "amount": "-1.00"}, row]
    file = workbook("台账", entries)
    preview = client.post(PATH + "preview", headers=actor, json=file).json()["data"]
    assert [r["outcome"] for r in preview] == [*states, "paid", "error", "error", "error", "skip"]
    assert "缺少完成时间" in preview[6]["reason"]
    assert (preview[6]["currency"], preview[6]["amount"]) == ("USD", "999.00")
    assert "amount" not in preview[8]
    assert all(r["amount"] == "100.20" for r in preview if r["outcome"] != "error")
    assert not db.scalar(text("SELECT count(*) FROM finance_request"))
    payload = {**file, "rows": list(range(2, 8))}
    confirmed = client.post(PATH + "confirm", headers=actor, json=payload).json()["data"]
    assert confirmed == preview
    assert client.get(SUMMARY, headers=actor).json()["data"]["count"] == 2
    assert client.get(SUMMARY + "?currency=USD", headers=actor).json()["data"]["total"] == "200.40"
    stored = db.execute(text("""SELECT project_id,creator_name,payee_name,payee_info,cooperation_month,
        cooperation_date,created_at AT TIME ZONE 'Asia/Shanghai' FROM finance_request LIMIT 1""")).one()
    assert stored == (pid, "历史达人", "收款乙", "测试资料", "", None, ROW["createdAt"])
    assert not db.scalar(text("SELECT count(*) FROM finance_request_file"))
    assert db.scalar(text("SELECT count(*) FROM finance_creator")) == 1
    export = client.get(PATH + "export?view=all", headers=actor).json()["data"]
    book = open_file(export)
    header, *records = list(book.active.values)
    assert header == HEADERS and len(records) == 6
    binary = client.get(PATH + "export?view=all&binary=true", headers=actor)
    assert binary.headers["content-type"] == MIME and binary.headers["cache-control"] == "no-store"
    assert unquote(binary.headers["content-disposition"]).endswith("''付款明细表.xlsx")
    exported = load_workbook(BytesIO(binary.content))
    assert list(exported.active.values) == [header, *records]
    exported.close()
    assert {r[0] for r in records} == {"审批中", "待付款", "已通过", "已撤回", "已拒绝"}
    assert next(r[14] for r in records if r[0] == "审批中") == "原经办人"
    assert all(r[2] == "验收员工" and r[3] == "历史达人" and r[10] == ROW["payeeInfo"] for r in records)
    assert all(r[18:] == (None, None) for r in records)
    book.close()
    for batch in [export, workbook("改名并调整行序", entries[:6][::-1])]:
        repeat = client.post(PATH + "confirm", headers=actor, json={**batch, "rows": list(range(2, 8))})
        assert [r["outcome"] for r in repeat.json()["data"]] == ["skip"] * 6
    assert db.scalar(text("SELECT count(*) FROM finance_request_event")) == 6
    assert db.scalar(text("SELECT count(*) FROM finance_paid_payment")) == 2
