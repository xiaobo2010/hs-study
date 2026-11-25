from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import billing
from app.core.config import settings
from app.core.deps import CurrentUser, get_current_user
from app.core.errors import error_body
from app.db.engine import get_db
from app.schemas.wenshu import MaterialMatchIn, MaterialMatchResponse, WenshuMeIn
from app.services import material_matching, wenshu

router = APIRouter(prefix="/chinese/wenshu", tags=["wenshu"])


def storage_error_response(used_bytes: int, limit_bytes: int) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {
            "code": "storage_quota_exceeded",
            "message": "storage quota exceeded",
            "request_id": uuid.uuid4().hex,
            "detail": {"usedBytes": used_bytes, "limitBytes": limit_bytes},
        }
    }
    return JSONResponse(body, status_code=413)


def version_conflict_response(current: int) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {
            "code": "wenshu_version_conflict",
            "message": "wenshu version conflict",
            "request_id": uuid.uuid4().hex,
            "detail": {"currentVersion": current},
        }
    }
    return JSONResponse(body, status_code=409)


@router.get("/library")
async def get_library(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await wenshu.load_library(db)


@router.get("/cards")
async def list_cards(
    q: str | None = Query(default=None, max_length=100),
    card_type: str | None = Query(default=None, alias="type", max_length=50),
    theme: str | None = Query(default=None, max_length=50),
    cursor: str | None = Query(default=None, max_length=512),
    limit: int = Query(default=20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        return await wenshu.search_cards(
            db, q=q, card_type=card_type, theme=theme, cursor=cursor, limit=limit
        )
    except wenshu.WenshuInvalidCursor:
        raise HTTPException(status_code=422, detail="invalid_cursor") from None


@router.post("/material-matches", response_model=MaterialMatchResponse)
async def material_matches(
    body: MaterialMatchIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    if not await billing.rate_limited(
        f"material_match:{user.id}", settings.memory_search_rate_per_minute
    ):
        return JSONResponse(
            status_code=429,
            content=error_body("MATERIAL_MATCH_RATE_LIMITED", "rate limited"),
        )
    return await material_matching.match_materials(
        db, user.id, body.text, body.scope, body.limit
    )


@router.get("/me")
async def get_me(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await wenshu.get_me(db, user.id)


@router.put("/me")
async def put_me(
    body: WenshuMeIn,
    if_match: str | None = Header(default=None, alias="If-Match"),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    data = body.model_dump(by_alias=True, exclude={"version"})
    try:
        return await wenshu.put_me(db, user, data, body.version, if_match)
    except wenshu.WenshuQuotaExceeded as exc:
        return storage_error_response(exc.used, exc.limit)
    except wenshu.WenshuVersionConflict as exc:
        return version_conflict_response(exc.current)
    except wenshu.WenshuVersionRequired:
        raise HTTPException(status_code=422, detail="wenshu_version_required") from None
    except wenshu.WenshuVersionMismatch:
        raise HTTPException(status_code=422, detail="wenshu_version_mismatch") from None
    except wenshu.WenshuPayloadTooLarge:
        raise HTTPException(status_code=413, detail="wenshu_payload_too_large") from None
    except wenshu.WenshuPayloadInvalid:
        raise HTTPException(status_code=422, detail="wenshu_payload_invalid") from None
