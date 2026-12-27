"""UAT image entry point. Development keeps using app.main:app."""
import os

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse

from app.db import engine
from app.main import app
from app.portal import Portal

VERSION = os.environ["CURRENT_SHA"]
REVISION = os.environ["TARGET_REV"]


@app.get("/admin-api/healthz", include_in_schema=False)
def readiness():
    try:
        with engine.connect() as connection:
            versions = connection.scalars(text("SELECT version_num FROM alembic_version")).all()
    except SQLAlchemyError:
        versions = []
    if versions != [REVISION]:
        return JSONResponse({"ready": False}, status_code=503)
    return {"ready": True, "revision": REVISION, "version": VERSION}


app.mount("/", Portal(directory=os.environ.get("DIST_DIR", "/app/dist")))
