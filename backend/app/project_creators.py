"""Creator names are unique across projects. Only active memberships are selectable."""
from typing import Annotated
from unicodedata import normalize

from fastapi import HTTPException
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session


def normalized_name(value: str) -> str:
    name = normalize("NFC", value.strip())
    if not name or len(name) > 160 or "\0" in name:
        raise ValueError("达人名称须为 1 至 160 个字符")
    return name


CreatorName = Annotated[str, AfterValidator(normalized_name)]


class CreatorBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    creatorNames: list[CreatorName] = Field(min_length=1)

    @field_validator("creatorNames")
    @classmethod
    def distinct_names(cls, names):
        return list(dict.fromkeys(names))


def add_creators(db: Session, project_id: int, names: list[str], actor_id: int, *, initial=False):
    return add_project_creators(db, [(project_id, name) for name in names], actor_id, initial=initial)


def add_project_creators(db: Session, links: list[tuple[int, str]], actor_id: int, *, initial=False):
    """Callers lock the projects. Resolve names once even when many projects share creators."""
    if not links:
        return 0
    params = {"projects": [pid for pid, _ in links], "names": [name for _, name in links],
              "actor": actor_id, "initial": initial}
    db.execute(text("""
        INSERT INTO finance_creator(name)
        SELECT DISTINCT name FROM unnest(CAST(:names AS text[])) AS names(name) ORDER BY name
        ON CONFLICT (name) DO NOTHING
    """), params)
    result = db.execute(text("""
        INSERT INTO finance_project_creator(project_id,creator_id,added_by,initial)
        SELECT batch.pid,c.id,:actor,:initial
        FROM unnest(CAST(:projects AS bigint[]), CAST(:names AS text[])) WITH ORDINALITY AS batch(pid,name,ord)
        JOIN finance_creator c USING (name) ORDER BY ord
        ON CONFLICT (project_id,creator_id) WHERE removed_at IS NULL DO NOTHING
    """), params)
    return result.rowcount


def project_names(db: Session, project_id: int, *, initial=False) -> list[str]:
    condition = "pc.initial" if initial else "pc.removed_at IS NULL"
    return list(db.scalars(text(f"""
        SELECT c.name FROM finance_project_creator pc JOIN finance_creator c ON c.id=pc.creator_id
        WHERE pc.project_id=:pid AND {condition} ORDER BY pc.id
    """), {"pid": project_id}))


def require_project_members(db: Session, project_id: int, creator: str, payee: str) -> None:
    # The KEY SHARE lock is also held through writes. Membership edits and project deletion take FOR UPDATE.
    if not db.scalar(text("""
        SELECT id FROM finance_project WHERE id=:pid AND deleted_at IS NULL FOR KEY SHARE
    """), {"pid": project_id}):
        raise HTTPException(422, "项目不存在")
    members = set(db.scalars(text("""
        SELECT c.name FROM finance_project_creator pc JOIN finance_creator c ON c.id=pc.creator_id
        WHERE pc.project_id=:pid AND pc.removed_at IS NULL AND c.name IN (:creator,:payee)
    """), {"pid": project_id, "creator": creator, "payee": payee}))
    if creator not in members:
        raise HTTPException(422, "请选择当前项目的达人")
    if payee not in members:
        raise HTTPException(422, "收款人必须是当前项目的达人")
