from contextlib import contextmanager
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

engine = create_engine(os.environ["DATABASE_URL"], pool_size=6, max_overflow=6, pool_timeout=10,
                       pool_recycle=1800, pool_pre_ping=True, hide_parameters=True,
                       connect_args={"options": "-c lock_timeout=3s -c statement_timeout=15s "
                                                "-c idle_in_transaction_session_timeout=30s"})
if engine.dialect.name != "postgresql":
    raise RuntimeError("DATABASE_URL must use PostgreSQL")


def database():
    with Session(engine) as db:
        yield db


def open_database(request):
    provider = request.app.dependency_overrides.get(database, database)
    return contextmanager(provider)()
