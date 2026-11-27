from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.core.deps import CurrentUser, get_current_user
from app.core.errors import error_body
from app.schemas.web_search import (
    WebSearchExtractRequest,
    WebSearchExtractResponse,
    WebSearchRequest,
    WebSearchResponse,
    WebSearchStatusOut,
)
from app.services.web_search import (
    WebSearchError,
    extract_web,
    search_available,
    search_web,
)

router = APIRouter(prefix="/web-search", tags=["web-search"])


def _error_response(exc: WebSearchError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(exc.code, exc.message),
    )


@router.get("/status", response_model=WebSearchStatusOut)
async def web_search_status(
    user: CurrentUser = Depends(get_current_user),
) -> WebSearchStatusOut:
    return WebSearchStatusOut(available=search_available(), provider="tavily")


@router.post("", response_model=WebSearchResponse)
async def run_web_search(
    payload: WebSearchRequest,
    user: CurrentUser = Depends(get_current_user),
) -> Any:
    try:
        result = await search_web(
            payload.query,
            max_results=payload.max_results,
            time_range=payload.time_range,
            user_id=user.id,
        )
    except WebSearchError as exc:
        return _error_response(exc)
    return WebSearchResponse(**result)


@router.post("/extract", response_model=WebSearchExtractResponse)
async def run_web_extract(
    payload: WebSearchExtractRequest,
    user: CurrentUser = Depends(get_current_user),
) -> Any:
    try:
        result = await extract_web(payload.url, user_id=user.id)
    except WebSearchError as exc:
        return _error_response(exc)
    return WebSearchExtractResponse(**result)
