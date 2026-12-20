import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db import engine
from check_dev_db import check_revision, main


def test_dev_check_accepts_head_and_leaves_unmigrated_databases_unchanged():
    with engine.connect() as connection:
        check_revision(connection)
        # Hide the real tables for this transaction without changing the test database version.
        connection.execute(text("SET LOCAL search_path TO pg_temp"))
        with pytest.raises(SystemExit, match="未初始化"):
            check_revision(connection)
        connection.execute(text("CREATE TEMP TABLE alembic_version (version_num text)"))
        connection.execute(text("INSERT INTO alembic_version VALUES ('older_schema')"))
        with pytest.raises(SystemExit, match="older_schema") as result:
            check_revision(connection)
        assert "alembic upgrade head" in str(result.value)
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "older_schema"


def test_dev_connection_failure_is_actionable_without_disclosing_credentials(monkeypatch):
    def unavailable():
        raise OperationalError(None, None, Exception("dev-secret"))

    monkeypatch.setattr(engine, "connect", unavailable)
    with pytest.raises(SystemExit, match="PostgreSQL.*DATABASE_URL") as result:
        main()
    assert "dev-secret" not in str(result.value)
