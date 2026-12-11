"""Durable employee events. Call inside the transaction that owns the action."""
from ipaddress import ip_address

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.orm import Session


def client_ip(request: Request) -> str | None:
    peer = request.client.host if request.client else None
    if peer:
        try:
            source = ip_address(peer)
            if source.is_private or source.is_loopback:
                return str(ip_address(request.headers.get("x-real-ip", "")))
        except ValueError:
            pass
    return peer


def record_employee_event(db: Session, request: Request, actor, target: int, action: str,
                          changes: str, result: int = 0):
    # Only explicitly formatted business changes enter the log. Never serialize the request.
    db.execute(text("""
        INSERT INTO iam_operation_log(actor_id,target_id,action,actor_email,actor_nickname,target_email,user_ip,changes,result_code)
        SELECT :actor,u.id,:action,:email,:nickname,u.email,:ip,:changes,:result FROM iam_user u WHERE u.id=:target
    """), {"actor": actor.id, "target": target, "action": action, "email": actor.email, "nickname": actor.nickname,
           "ip": client_ip(request), "changes": changes, "result": result})


def role_change_text(db: Session, previous: set[int], selected: set[int]) -> str:
    rows = db.execute(text("SELECT id,coalesce(name,code) FROM iam_role WHERE id=ANY(:ids) ORDER BY id"),
                      {"ids": sorted(previous | selected)}).all()
    before = "、".join(name for rid, name in rows if rid in previous)
    after = "、".join(name for rid, name in rows if rid in selected)
    return f"角色由「{before}」调整为「{after}」。"
