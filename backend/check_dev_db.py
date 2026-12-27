"""Read-only check for dev:all, before either development server starts."""
import os
from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.exc import OperationalError, SQLAlchemyError


def check_revision(connection):
    config = Config(str(Path(__file__).with_name("alembic.ini")))
    expected = ScriptDirectory.from_config(config).get_heads()
    current = MigrationContext.configure(connection).get_current_heads()
    if set(current) != set(expected):
        raise SystemExit(
            f"开发数据库版本不匹配，当前为 {', '.join(current) or '未初始化'}，需要 {', '.join(expected)}。\n"
            "请先核对 DATABASE_URL。确认是待升级的本地开发库后，在仓库根目录执行 "
            "uv run --locked --directory backend alembic upgrade head"
        )


def main():
    os.environ.setdefault("PGCONNECT_TIMEOUT", "5")
    try:
        from app.db import engine

        with engine.connect() as connection:
            check_revision(connection)
    except OperationalError:
        raise SystemExit(
            "无法连接开发数据库。请确认 PostgreSQL 已启动，检查 DATABASE_URL、库名和账号后重试。"
        ) from None
    except (SQLAlchemyError, ValueError, RuntimeError, ImportError):
        # Do not print connection strings, driver errors or credentials in the terminal.
        raise SystemExit("无法检查开发数据库。请核对 DATABASE_URL 和读取数据库版本的权限。") from None


if __name__ == "__main__":
    main()
