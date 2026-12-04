"""Durable employee events. Call inside the transaction that owns the action."""
from fastapi import Request
from sqlalchemy import text
from sqlalchemy.orm import Session


def record_employee_event(db: Session, request: Request, actor, target: int, action: str,
                          changes: str, result: int = 0):
    # Only explicitly formatted business changes enter the log. Never serialize the request.
    db.execute(text("""
        INSERT INTO iam_operation_log(actor_id,target_id,action,actor_email,actor_nickname,target_email,user_ip,changes,result_code)
        SELECT :actor,u.id,:action,:email,:nickname,u.email,:ip,:changes,:result FROM iam_user u WHERE u.id=:target
    """), {"actor": actor.id, "target": target, "action": action, "email": actor.email, "nickname": actor.nickname,
           "ip": request.client.host if request.client else None, "changes": changes, "result": result})


def role_change_text(db: Session, previous: set[int], selected: set[int]) -> str:
    rows = db.execute(text("SELECT id,coalesce(name,code) FROM iam_role WHERE id=ANY(:ids) ORDER BY id"),
                      {"ids": sorted(previous | selected)}).all()
    before = "、".join(name for rid, name in rows if rid in previous)
    after = "、".join(name for rid, name in rows if rid in selected)
    return f"角色由「{before}」调整为「{after}」。"
