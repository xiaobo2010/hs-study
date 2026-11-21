from __future__ import annotations

import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

_MESSAGES = {
    "missing_identity": "missing identity",
    "missing_session": "missing session",
    "forbidden": "forbidden",
    "owner_required": "owner required",
    "not_found": "not found",
    "job_not_found": "job not found",
    "task_not_found": "task not found",
    "word_not_found": "word not found",
    "content_not_found": "content not found",
    "asset_not_found": "asset not found",
    "attempt_not_found": "attempt not found",
    "invalid_cursor": "invalid cursor",
    "validation_error": "invalid request parameters",
    "rate_limited": "rate limited",
    "generation_unavailable": "generation unavailable",
    "idempotency_key_conflict": "idempotency key reused with different payload",
    "AI_QUOTA_EXCEEDED": "monthly quota exceeded",
    "AI_RATE_LIMITED": "rate limited",
    "AI_NO_PROVIDER": "no ai provider configured",
}


def _code_of(detail: object) -> str:
    if isinstance(detail, str) and detail != "Not Found":
        return detail
    return "not_found" if detail == "Not Found" else "error"


def error_body(code: str, message: str | None = None) -> dict:
    return {
        "error": {
            "code": code,
            "message": message or _MESSAGES.get(code, code),
            "request_id": uuid.uuid4().hex,
        }
    }


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def _http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _code_of(exc.detail)
        return JSONResponse(status_code=exc.status_code, content=error_body(code))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content=error_body("validation_error"))
