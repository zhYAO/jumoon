import os

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True, hide_parameters=True)
if engine.dialect.name != "postgresql":
    raise RuntimeError("DATABASE_URL must use PostgreSQL")


def database():
    with Session(engine) as db:
        yield db
