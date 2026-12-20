"""Resolve names for a single import. Persist a choice only after its payment was written."""
from collections import defaultdict
from hashlib import sha256
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, PositiveInt
from sqlalchemy import text

from app.project_creators import CreatorName, add_project_creators


def source_key(sheet, kind, name):
    # Matching needs equality only, not a second directory of original staff names.
    return sha256(f"{sheet}\0{kind}\0{name}".encode()).digest()


class CreatorChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    projectId: PositiveInt
    source: CreatorName
    target: PositiveInt | Literal["add"]


def project_members(db, project_ids):
    if not project_ids:
        return []
    return db.execute(text("""
        SELECT pc.project_id, pc.id, c.name
        FROM finance_project_creator pc JOIN finance_creator c ON c.id=pc.creator_id
        JOIN finance_project p ON p.id=pc.project_id
        WHERE pc.project_id=ANY(CAST(:ids AS bigint[])) AND pc.removed_at IS NULL AND p.deleted_at IS NULL
        ORDER BY pc.project_id, c.name, pc.id
    """), {"ids": sorted(project_ids)}).all()


class ImportDirectory:
    def __init__(self, db, actor, sheet, file, confirm):
        self.actor = actor
        self.sheet = sheet
        self.file = file
        self.projects, self.employees = defaultdict(set), defaultdict(set)
        self.project_names, self.employee_names = {}, {}
        self.suggestions = {}
        self.confirmed = {}
        # Serialize concurrent imports. Project/member edits and deletion take FOR UPDATE.
        if confirm:
            db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('finance excel import',0))"))
        lock = " ORDER BY id FOR KEY SHARE" if confirm else ""
        for pid, name in db.execute(text("SELECT id,name FROM finance_project WHERE deleted_at IS NULL" + lock)):
            self.projects[name].add(pid)
            self.project_names[pid] = name
        for uid, email, name in db.execute(text("""
            SELECT id,email,nickname FROM iam_user WHERE deleted_at IS NULL AND enabled
        """ + lock)):
            self.employees[email.casefold()].add(uid)
            self.employees[name.casefold()].add(uid)
            self.employee_names[uid] = name
        if not confirm:
            for key, project, employee, member in db.execute(text("""
                SELECT source_key,project_id,applicant_id,membership_id FROM finance_import_match WHERE owner_id=:actor
            """), {"actor": actor}):
                if project in self.project_names or employee in self.employee_names or member is not None:
                    self.suggestions[key] = project or employee or member

    def resolve(self, row, kind):
        name = row[kind]
        if kind == "project":
            ids, names, chosen = self.projects.get(name, set()), self.project_names, self.file.projects.get(name)
            label = "项目"
        else:
            ids = self.employees.get(name.casefold(), set())
            names, chosen, label = self.employee_names, self.file.employees.get(name), "发起人"
        if chosen is not None:
            if not name or chosen not in names or (len(ids) == 1 and chosen not in ids):
                raise HTTPException(422, label + "匹配已失效，请返回上传重新校验")
            row[kind] = names[chosen]
            return chosen
        if len(ids) == 1:
            return next(iter(ids))
        if name:
            row["unmatched" + kind.title()] = name
            key = source_key(self.sheet, kind, name)
            if key in self.suggestions:
                row["suggested" + kind.title()] = self.suggestions[key]
        return None

    def remember(self, source):
        for kind, mapping in [("project", self.file.projects), ("applicant", self.file.employees)]:
            name = str(source.get(kind) or "").strip()
            if name in mapping:
                key = source_key(self.sheet, kind, name)
                self.confirmed[key] = (kind, mapping[name])

    def save(self, db):
        if self.confirmed:
            db.execute(text("""
                INSERT INTO finance_import_match(owner_id,source_key,project_id,applicant_id,membership_id)
                VALUES (:actor,:key,:project,:applicant,:member)
                ON CONFLICT (owner_id,source_key) DO UPDATE SET
                    project_id=excluded.project_id, applicant_id=excluded.applicant_id,
                    membership_id=excluded.membership_id, updated_at=now()
            """), [{"actor": self.actor, "key": key,
                    "project": target if kind == "project" else None,
                    "applicant": target if kind == "applicant" else None,
                    "member": target if kind == "member" else None}
                   for key, (kind, target) in self.confirmed.items()])


class ImportCreators:
    def __init__(self, db, directory, project_ids):
        self.directory = directory
        self.by_name = {}
        self.by_id = {}
        for pid, mid, name in project_members(db, project_ids):
            self.by_name[pid, name] = mid
            self.by_id[pid, mid] = name
        self.choices = {(c.projectId, c.source): c.target for c in directory.file.creators}
        if len(self.choices) != len(directory.file.creators):
            raise HTTPException(422, "同一项目的同一达人只能匹配一次")
        self.additions = {}

    def resolve(self, row, payment):
        fields = payment.fields
        pid, name = fields["projectId"], fields["creatorName"]
        row.update(projectId=pid, project=self.directory.project_names[pid], creatorName=name)
        target = self.choices.get((pid, name))
        member = self.by_name.get((pid, name))
        if member:
            if target not in (None, "add", member):
                raise HTTPException(422, "项目中已有同名达人，请返回上传重新匹配")
            return True
        if target == "add":
            row["willAddCreator"] = True
            return True
        key = source_key(self.directory.sheet, f"creator:{pid}", name)
        if target is None:
            row.update(unmatchedCreator=name, outcome="error", reason="请先匹配该项目的达人")
            suggested = self.directory.suggestions.get(key)
            if (pid, suggested) in self.by_id:
                row["suggestedCreator"] = suggested
            return False
        resolved = self.by_id.get((pid, target))
        if not resolved:
            raise HTTPException(422, "达人已移出或不属于对应项目，请返回上传重新匹配")
        # D names the creator. A separately named historical payee must be preserved.
        if fields["payeeName"] == name:
            fields["payeeName"] = resolved
        fields["creatorName"] = resolved
        row.update(creatorName=resolved, originalCreator=name)
        return True

    def remember(self, row):
        pid = row.get("projectId")
        if row.get("willAddCreator"):
            self.additions[pid, row["creatorName"]] = None
        if original := row.get("originalCreator"):
            key = source_key(self.directory.sheet, f"creator:{pid}", original)
            self.directory.confirmed[key] = ("member", self.choices[pid, original])

    def save(self, db):
        add_project_creators(db, list(self.additions), self.directory.actor)
