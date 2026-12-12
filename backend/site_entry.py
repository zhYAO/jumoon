"""UAT image entry point. Development keeps using app.main:app."""
import os
from pathlib import Path

from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from app.db import engine
from app.main import app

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


class Portal(StaticFiles):
    """Only client-side routes can fall back to the SPA shell."""

    async def get_response(self, path, scope):
        if scope["path"].split("/", 2)[1] == "admin-api":
            raise HTTPException(404)
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or "." in Path(path).name:
                raise
            return await super().get_response("index.html", scope)


# The existing request middleware sets no-store, including for fixed-name assets.
app.mount("/", Portal(directory=os.environ.get("DIST_DIR", "/app/dist")))
