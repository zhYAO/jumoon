"""Provision an employee locally, using a password prompt rather than command-line secrets."""
import argparse
from getpass import getpass

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import engine
from app.iam.sessions import hasher


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    parser.add_argument("nickname")
    role = parser.add_mutually_exclusive_group(required=True)
    role.add_argument("--admin", action="store_true", help="Initialize the single super administrator")
    role.add_argument("--role", action="append", choices=["manager", "pm", "bd", "operator", "finance", "executive"])
    args = parser.parse_args()
    password = getpass("Initial password: ")
    if len(password) < 6:
        parser.error("Initial password must have at least six characters")
    try:
        with Session(engine) as db, db.begin():
            uid = db.scalar(text("""
                INSERT INTO iam_user(email,nickname,password_hash) VALUES (:email,:nickname,:hash)
                RETURNING id
            """), {"email": args.email.strip().lower(), "nickname": args.nickname, "hash": hasher.hash(password)})
            codes = {"super_admin"} if args.admin else set(args.role)
            role_ids = db.scalars(text("""
                SELECT id FROM iam_role WHERE code=ANY(:codes) AND enabled ORDER BY id FOR SHARE
            """), {"codes": sorted(codes)}).all()
            if len(role_ids) != len(codes):
                parser.error("所选角色不存在或已停用")
            db.execute(text("INSERT INTO iam_user_role(user_id,role_id) VALUES (:uid,:rid)"),
                       [{"uid": uid, "rid": role_id} for role_id in role_ids])
    except IntegrityError as error:
        constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
        if constraint == "iam_one_super_admin":
            parser.error("系统已存在超级管理员")
        if constraint == "iam_user_email_key":
            parser.error("工作邮箱已存在")
        raise


if __name__ == "__main__":
    main()
