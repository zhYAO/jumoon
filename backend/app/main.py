import json
import logging
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.payment_excel import router as excel_router
from app.payment_forms import validation_message as payment_validation_message
from app.payment_requests import router as requests_router
from app.projects import router as projects_router
from app.finance import router as finance_router
from app.iam.auth import router
from app.iam.roles import router as roles_router
from app.iam.operate_logs import router as logs_router
from app.iam.users import router as users_router

app = FastAPI(title="JUMOON Admin API")
app.include_router(router)
app.include_router(users_router)
app.include_router(roles_router)
app.include_router(logs_router)
app.include_router(finance_router)
app.include_router(projects_router)
app.include_router(requests_router)
app.include_router(excel_router)


@app.middleware("http")
async def request_metadata(request: Request, call_next):
    request_id = uuid4().hex
    started = perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        # Only the static portal opts public build artifacts into revalidation.
        if request.scope["path"].startswith("/admin-api") or "Cache-Control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        # Never include the login payload, query string, Cookie or Authorization header.
        route = request.scope.get("route")
        logging.getLogger("uvicorn.error").info(json.dumps({
            "request_id": request_id, "method": request.method,
            "route": getattr(route, "path", None), "status": status,
            "duration_ms": round((perf_counter() - started) * 1000, 1),
        }))


@app.exception_handler(HTTPException)
async def http_error(request, error):
    return JSONResponse({"code": error.status_code, "msg": error.detail, "data": None},
                        status_code=error.status_code)


@app.exception_handler(RequestValidationError)
async def invalid_form(request, error):
    msg = "请检查表单字段"
    route = request.scope.get("route")
    if getattr(route, "path", None) in (
        f"{requests_router.prefix}/create", f"{requests_router.prefix}/{{rid:int}}/action",
    ):
        msg = payment_validation_message(error.errors()) or msg
    return JSONResponse({"code": 422, "msg": msg, "data": None}, status_code=422)
