"""Payment imports must respect active project membership through confirmation."""
from fastapi import HTTPException
from sqlalchemy import event, text

from app.payment_workbook import workbook
from app.project_creators import project_names
from payment_fixtures import payment_project
from test_finance_and_reset import PAID, account, auth, role
from test_payment_sheet import PATH, ROW


def choice(pid, name, target):
    return {"projectId": pid, "source": name, "target": target}


def post(client, headers, data, action="preview", status=200):
    response = client.post(PATH + action, headers=headers, json=data)
    assert response.status_code == status, response.text
    return response.json()["data"]


def test_picker_previews_group_only_unresolved_names_then_fall_back_to_complete_rows(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    actor = auth(client, login)
    a = payment_project(db, uid, "春季", ("甲",))
    b = payment_project(db, uid, "秋季", ("乙",))
    file = workbook("分步匹配", [ROW, {**ROW, "amount": 20}, {**ROW, "project": "秋季"}])
    names = post(client, actor, file, "preview?step=names")
    assert names == {"matches": [{"unmatchedProject": "原表项目", "count": 2},
                                 {"unmatchedApplicant": "原员工", "count": 3}]}
    partial = {**file, "employees": {"原员工": uid}}
    assert post(client, actor, partial, "preview?step=creators") == {"matches": [
        {"projectId": b, "project": "秋季", "unmatchedCreator": "历史达人", "count": 1}]}
    mapped = {**partial, "projects": {"原表项目": a}}
    for step in ("names", "creators"):
        assert post(client, actor, mapped, "preview?step=" + step) == {"matches": [
            {"projectId": a, "project": "春季", "unmatchedCreator": "历史达人", "count": 2},
            {"projectId": b, "project": "秋季", "unmatchedCreator": "历史达人", "count": 1}]}
    assert post(client, actor, mapped, "preview?step=rows") == post(client, actor, mapped)
    selected = {**mapped, "creators": [choice(a, "历史达人", "add"), choice(b, "历史达人", "add")]}
    full = post(client, actor, selected)
    assert post(client, actor, selected, "preview?step=names") == full
    assert not db.scalar(text("SELECT count(*) FROM finance_import_match"))
    assert post(client, actor, {**selected, "rows": [2, 3, 4]}, "confirm") == full
    # A repeat with the same mappings must not prompt the user about skipped rows.
    assert [r["outcome"] for r in post(client, actor, mapped, "preview?step=names")] == ["skip"] * 3
    next_file = workbook("后续", [{**ROW, "amount": 15}])
    assert post(client, actor, next_file, "preview?step=names") == {"matches": [
        {"unmatchedProject": "原表项目", "suggestedProject": a, "count": 1},
        {"unmatchedApplicant": "原员工", "suggestedApplicant": uid, "count": 1}]}


def test_aliases_are_scoped_by_project_and_importer_and_do_not_replace_separate_payees(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    manager = auth(client, login)
    _, other = account(db, "finance")
    finance = auth(client, other)
    a = payment_project(db, uid, "春季", ("甲", "甲二"))
    b = payment_project(db, uid, "秋季", ("乙",))
    options = post(client, finance, [a, b], "creator-options")
    assert not options["canAdd"]
    assert {k: {m["label"] for m in names} for k, names in options["projects"].items()} == {
        str(a): {"甲", "甲二"}, str(b): {"乙"}}
    first, second = (m["value"] for m in options["projects"][str(a)])
    third = options["projects"][str(b)][0]["value"]
    row = {**ROW, "project": "春季", "applicant": login["email"]}
    rows = [row, {**row, "project": "秋季", "payeeInfo": "历史资料"}]
    file = workbook("分项目别名", rows)
    assert [r["unmatchedCreator"] for r in post(client, finance, file)] == ["历史达人"] * 2
    forged = {**file, "creators": [choice(a, "历史达人", third)], "rows": [2]}
    for action in ["preview", "confirm"]:
        post(client, finance, forged, action, 422)
    mapping = [choice(a, "历史达人", first), choice(b, "历史达人", third)]
    data = {**file, "creators": mapping, "rows": [2, 3]}
    preview = post(client, finance, data)
    assert [(r["creatorName"], r["originalCreator"]) for r in preview] == [("甲", "历史达人"), ("乙", "历史达人")]
    assert not db.scalar(text("SELECT count(*) FROM finance_import_match"))
    assert post(client, finance, data, "confirm") == preview
    assert db.execute(text("SELECT creator_name,payee_name FROM finance_request ORDER BY id")).all() == [
        ("甲", "收款乙"), ("乙", "乙")]
    next_file = workbook("下一批", [{**r, "amount": 200} for r in rows])
    assert [r["suggestedCreator"] for r in post(client, finance, next_file)] == [first, third]
    compact = post(client, finance, next_file, "preview?step=creators")["matches"]
    assert [r["suggestedCreator"] for r in compact] == [first, third]
    assert all("suggestedCreator" not in r for r in post(client, manager, next_file))
    changed = {**next_file, "rows": [2], "creators": [choice(a, "历史达人", second)]}
    assert post(client, finance, changed, "confirm")[0]["creatorName"] == "甲二"
    following = workbook("第三批", [{**row, "amount": 300}])
    assert post(client, finance, following)[0]["suggestedCreator"] == second
    assert client.delete(f"/admin-api/project/{a}/creators/{second}", headers=manager).status_code == 200
    assert "suggestedCreator" not in post(client, finance, following)[0]
    post(client, finance, {**changed, **following}, "confirm", 422)
    # Re-uploading either the original or the exported workbook does not restore removed links.
    exported = client.get(PATH + "export?view=all", headers=manager).json()["data"]
    for upload in (file, exported):
        assert all(r["outcome"] == "skip" for r in post(client, manager, upload))
    assert project_names(db, a) == ["甲"] and project_names(db, b) == ["乙"]


def test_add_requires_project_permission_and_only_committed_rows_create_links(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    manager = auth(client, login)
    owner, other = account(db, "finance")
    finance = auth(client, other)
    _, limited = account(db, "operator")
    a = payment_project(db, owner, "春季", ())
    b = payment_project(db, owner, "冬季", ("已存在",))
    post(client, auth(client, limited), [a], "creator-options", 403)
    assert post(client, manager, [a], "creator-options") == {"projects": {}, "canAdd": True}
    row = {**ROW, "project": "春季", "applicant": login["email"], "creatorName": "新达人"}
    file = workbook("批量维护", [row, {**row, "amount": 20}, {**row, "project": "冬季"}, row,
                                 {**row, "creatorName": "未选中"}, {**row, "creatorName": "无效", "amount": -5},
                                 {**row, "creatorName": "未匹配"}, {**row, "project": "冬季", "creatorName": "已存在"}])
    data = {**file, "rows": [2, 3, 4, 5, 7, 8, 9],
            "creators": [choice(a, "新达人", "add"), choice(b, "新达人", "add"),
                         choice(a, "未选中", "add"), choice(a, "无效", "add"), choice(a, "额外", "add")]}
    for action in ["preview", "confirm"]:
        post(client, finance, data, action, 403)
    post(client, manager, {**data, "creators": data["creators"] * 2}, status=422)
    assert post(client, manager, file)[0]["outcome"] == "error"
    preview = post(client, manager, data)
    assert [r["row"] for r in preview if r.get("willAddCreator")] == [2, 3, 4, 6]
    assert not db.scalar(text("SELECT count(*) FROM finance_request"))
    assert project_names(db, a) == [] and project_names(db, b) == ["已存在"]
    confirmed = post(client, manager, data, "confirm")
    assert [r["outcome"] for r in confirmed] == ["paid", "paid", "paid", "skip", "skip", "error", "error", "paid"]
    assert [r["row"] for r in confirmed if r.get("willAddCreator")] == [2, 3, 4]
    assert project_names(db, a) == ["新达人"] and project_names(db, b) == ["已存在", "新达人"]
    assert db.scalar(text("SELECT count(*) FROM finance_creator")) == 2
    assert db.scalar(text("SELECT count(*) FROM finance_project_creator WHERE added_by=:uid AND NOT initial"), {"uid": uid}) == 2
    assert db.scalar(text("SELECT count(*) FROM finance_request")) == 4
    member = db.scalar(text("SELECT id FROM finance_project_creator WHERE project_id=:pid"), {"pid": a})
    assert client.delete(f"/admin-api/project/{a}/creators/{member}", headers=manager).status_code == 200
    assert post(client, manager, data, "confirm")[0]["outcome"] == "skip"
    assert project_names(db, a) == []
    assert db.scalar(text("SELECT count(*) FROM finance_request")) == 4


def test_invalid_membership_aborts_whole_confirmation_and_rejects_stale_choices(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    manager = auth(client, login)
    pid = payment_project(db, uid, "项目", ("在册",))
    member = post(client, manager, [pid], "creator-options")["projects"][str(pid)][0]["value"]
    row = {**ROW, "project": "项目", "applicant": login["email"]}
    data = {**workbook("同时操作", [row, {**row, "creatorName": "表中别名"}]), "rows": [2, 3],
            "creators": [choice(pid, "历史达人", "add"), choice(pid, "表中别名", member)]}
    assert all(r["outcome"] == "paid" for r in post(client, manager, data))
    assert client.delete(f"/admin-api/project/{pid}/creators/{member}", headers=manager).status_code == 200
    post(client, manager, data, "confirm", 422)
    for table in ("finance_request", "finance_paid_payment", "finance_import_match"):
        assert not db.scalar(text(f"SELECT count(*) FROM {table}"))
    assert not project_names(db, pid)


def test_late_batch_failure_rolls_back_the_whole_file_then_retry_preserves_order(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    actor = auth(client, login)
    pid = payment_project(db, uid, "批量导入", ())
    rows = [{**ROW, "amount": n, "state": "paid" if n % 2 else "pending"} for n in range(1, 206)]
    payload = {**workbook("跨批次", rows), "rows": list(range(2, 207)),
               "projects": {"原表项目": pid}, "employees": {"原员工": uid}, "creators": [choice(pid, "历史达人", "add")]}
    batches = []

    def stop_second_batch(conn, cursor, statement, params, context, many):
        if many and "INSERT INTO finance_request(" in statement:
            batches.append(len(params))
            if len(batches) == 2:
                raise HTTPException(409, "模拟后续批次中断")

    event.listen(db, "after_cursor_execute", stop_second_batch)
    try:
        post(client, actor, payload, "confirm", 409)
    finally:
        event.remove(db, "after_cursor_execute", stop_second_batch)
    assert batches == [200, 5]
    for table in ("finance_request", "finance_request_event", "finance_paid_payment", "finance_import_match"):
        assert db.scalar(text(f"SELECT count(*) FROM {table}")) == 0
    assert not project_names(db, pid)
    confirmed = post(client, actor, payload, "confirm")
    assert [r["outcome"] for r in confirmed] == [r["state"] for r in rows]
    assert list(db.scalars(text("SELECT amount FROM finance_request ORDER BY id"))) == list(range(1, 206))
    assert list(db.scalars(text("SELECT amount FROM finance_paid_payment ORDER BY id"))) == list(range(1, 206, 2))
    assert db.scalar(text("SELECT count(*) FROM finance_request_event WHERE action='导入付款明细表'")) == len(rows)
    assert project_names(db, pid) == ["历史达人"]
    assert all(r["outcome"] == "skip" for r in post(client, actor, payload, "confirm"))


def test_payment_lists_default_to_ten_and_use_requested_offset(employee):
    client, db, uid, login = employee
    role(db, uid, "manager")
    actor = auth(client, login)
    payment_project(db, uid, "分页", ("历史达人",))
    rows = [{**ROW, "project": "分页", "applicant": login["email"], "amount": n} for n in range(1, 56)]
    post(client, actor, {**workbook("分页", rows), "rows": list(range(2, 57))}, "confirm")
    for url in ["/admin-api/finance/requests/page", PAID]:
        def page(**params):
            result = client.get(url, headers=actor, params=params).json()["data"]
            assert result["total"] == 55
            return [r["id"] for r in result["list"]]
        all_rows = page(pageSize=100)
        assert len(set(all_rows)) == 55
        assert page() == all_rows[:10] and page(pageNo=2) == all_rows[10:20]
        assert page(pageNo=2, pageSize=20) == all_rows[20:40]
        assert page(pageNo=2, pageSize=50) == all_rows[50:]
        assert page(pageNo=3, pageSize=50) == []
        for size in (0, 101):
            assert client.get(url, headers=actor, params={"pageSize": size}).status_code == 422
