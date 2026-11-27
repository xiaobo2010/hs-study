from __future__ import annotations

import asyncio
import importlib.metadata
import re
import secrets
import string
from datetime import datetime, timedelta, timezone
from importlib.metadata import PackageNotFoundError
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import billing, providers, quota as quota_service, registry
from app.ai.config import ai_settings
from app.ai.ocr import OcrError, resolve_engine_for
from app.core import idempotency, storage_quota
from app.core.admin_audit import quota_audit, record_audit
from app.core.config import settings
from app.core.deps import require_owner
from app.core.grants import (
    active_grants,
    active_grants_for,
    as_utc,
    code_hint,
    effective_plan,
    grant_view,
    hash_code,
    merged_plan,
)
from app.db.engine import get_db
from app.schemas.common import APIModel
from app.models.ai import AiApiKey, AiQuota, AiUsageLog
from app.models.asset import Asset
from app.models.asset_blob import AssetBlob
from app.models.jobs import Job
from app.models.redeem import RedeemCode, Redemption, UserPlanGrant
from app.models.study import ContentItem
from app.models.user import User
from app.models.writing import WritingMaterial
from app.services.content_review import review_content, review_state

router = APIRouter(prefix="/admin", tags=["admin"])

_ALPHABET = string.ascii_uppercase + string.digits
_CODE_PARTS = 2
_PART_LEN = 8
_GRANT_KEYS = {"af", "plan", "planDays"}
_STORAGE_FILENAME_RE = re.compile(r"^[0-9a-f]{32}\.(jpg|png|webp)$")


class StorageGcIn(APIModel):
    dry_run: bool = True


class RedeemCodeIn(APIModel):
    grants: dict
    max_uses: int = 1
    expires_in_days: int | None = None
    note: str | None = None


class RedeemCodePatch(APIModel):
    enabled: bool | None = None
    note: str | None = None


class LimitIn(APIModel):
    limit: int


class PlanIn(APIModel):
    plan: str
    expires_at: str | None = None


class VariantVerificationIn(APIModel):
    status: str
    note: str | None = None
    expected_version: int | None = Field(default=None, ge=1, strict=True)


class MaterialVerificationIn(APIModel):
    status: str
    note: str | None = None
    expected_version: int | None = Field(default=None, ge=1, strict=True)


class ContentReviewIn(APIModel):
    decision: Literal["retain", "remove"]
    note: str | None = None
    expected_version: int | None = Field(default=None, ge=1, strict=True)


_VERIFICATION_VALUES = frozenset({"verified", "failed"})
_ITEM_TYPES = frozenset({"variant", "material"})


def _new_code() -> str:
    parts = [
        "".join(secrets.choice(_ALPHABET) for _ in range(_PART_LEN))
        for _ in range(_CODE_PARTS)
    ]
    return "STAIRS-" + "-".join(parts)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _code_view(row: RedeemCode) -> dict:
    return {
        "id": row.id,
        "codeHint": row.code_hint,
        "grants": row.grants or {},
        "maxUses": row.max_uses,
        "usedCount": row.used_count,
        "enabled": row.enabled,
        "expiresAt": _iso(row.expires_at),
        "note": row.note,
        "createdAt": _iso(row.created_at),
    }


def _code_audit_view(row: RedeemCode) -> dict:
    view = _code_view(row)
    view.pop("codeHint")
    view.pop("note")
    view["hasNote"] = bool(row.note)
    return view


def _period_range(period: str | None) -> tuple[str, datetime, datetime]:
    value = period or quota_service.period_now()
    try:
        start = datetime.strptime(value, "%Y%m")
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid_period") from None
    tz = ZoneInfo(ai_settings().quota_tz)
    start = start.replace(tzinfo=tz)
    end = datetime(start.year + (start.month == 12), start.month % 12 + 1, 1, tzinfo=tz)
    return value, start, end


def _variant_queue_view(row: ContentItem) -> dict:
    return {
        "id": row.id,
        "subject": row.subject,
        "kind": row.kind,
        "sourceType": row.source_type,
        "difficulty": row.difficulty,
        "stem": row.stem,
        "answer": row.answer,
        "explanation": row.explanation,
        "knowledgePointIds": row.knowledge_point_ids or [],
        "createdBy": row.created_by,
        "verificationStatus": row.verification_status,
        "version": row.version,
        **review_state(row.verification_status),
    }


def _material_queue_view(row: WritingMaterial) -> dict:
    return {
        "id": row.id,
        "userId": row.user_id,
        "kind": row.kind,
        "title": row.title,
        "content": row.content,
        "themes": row.themes or [],
        "angles": row.angles or [],
        "source": row.source,
        "note": row.note,
        "createdAt": _iso(row.created_at),
        "verification": row.verification,
        **review_state(row.verification),
    }


def _version() -> str:
    try:
        return importlib.metadata.version("hs-study-backend")
    except PackageNotFoundError:
        return "unknown"


async def _ocr_engine(db: AsyncSession, plan: str | None) -> str:
    try:
        engine, _ = await resolve_engine_for(db, plan)
    except OcrError:
        return "none"
    return engine


def _parse_cursor(cursor: str | None) -> int | None:
    if not cursor:
        return None
    try:
        return int(cursor)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid_cursor") from None


def _parse_expires(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid_expires_at") from None
    return as_utc(parsed)


def _validate_grants(raw: object) -> dict:
    if not isinstance(raw, dict):
        raise HTTPException(status_code=422, detail="invalid_grants")
    if not raw or set(raw) - _GRANT_KEYS:
        raise HTTPException(status_code=422, detail="invalid_grants")
    grants: dict = {}
    if "af" in raw:
        af = raw["af"]
        if isinstance(af, bool) or not isinstance(af, int) or af < 0:
            raise HTTPException(status_code=422, detail="invalid_af")
        grants["af"] = af
    if "plan" in raw:
        if raw["plan"] not in ("premium", "ultra"):
            raise HTTPException(status_code=422, detail="invalid_plan")
        grants["plan"] = str(raw["plan"])
    if "planDays" in raw:
        days = raw["planDays"]
        if isinstance(days, bool) or not isinstance(days, int) or days <= 0:
            raise HTTPException(status_code=422, detail="invalid_plan_days")
        if "plan" not in grants:
            raise HTTPException(status_code=422, detail="invalid_grants")
        grants["planDays"] = days
    if "af" not in grants and "plan" not in grants:
        raise HTTPException(status_code=422, detail="invalid_grants")
    return grants


async def _quota_map(db: AsyncSession, user_ids: list[int]) -> dict[int, AiQuota]:
    if not user_ids:
        return {}
    rows = (
        (
            await db.execute(
                select(AiQuota).where(
                    AiQuota.user_id.in_(user_ids),
                    AiQuota.period == quota_service.period_now(),
                    AiQuota.kind == quota_service.KIND,
                )
            )
        )
        .scalars()
        .all()
    )
    return {row.user_id: row for row in rows}


def _user_view(user: User, merged: str, row: AiQuota | None) -> dict:
    return {
        "id": user.id,
        "authentikUid": user.authentik_uid,
        "username": user.username,
        "email": user.email,
        "groupPlan": user.plan or "free",
        "effectivePlan": merged,
        "role": user.role,
        "lastLoginAt": _iso(user.last_login_at),
        "createdAt": _iso(user.created_at),
        "quota": {
            "period": quota_service.period_now(),
            "used": row.used if row is not None else 0,
            "limit": row.limit_count
            if row is not None
            else quota_service.default_limit_for(merged),
        },
    }


async def _target(db: AsyncSession, user_id: int) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="user_not_found")
    return user


async def _recent_redemptions(db: AsyncSession, user_id: int, limit: int) -> list[dict]:
    rows = (
        await db.execute(
            select(Redemption, RedeemCode)
            .outerjoin(RedeemCode, Redemption.code_id == RedeemCode.id)
            .where(Redemption.user_id == user_id)
            .order_by(Redemption.id.desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "codeHint": code.code_hint if code is not None else None,
            "granted": redemption.granted or {},
            "createdAt": _iso(redemption.created_at),
        }
        for redemption, code in rows
    ]


@router.post("/redeem-codes", status_code=201)
async def create_redeem_code(
    body: RedeemCodeIn,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    grants = _validate_grants(body.grants)
    if not 1 <= body.max_uses <= 1000:
        raise HTTPException(status_code=422, detail="invalid_max_uses")
    if body.expires_in_days is not None and body.expires_in_days <= 0:
        raise HTTPException(status_code=422, detail="invalid_expires_in_days")
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=body.expires_in_days)
        if body.expires_in_days is not None
        else None
    )
    for _ in range(5):
        code = _new_code()
        row = RedeemCode(
            code_hash=hash_code(code),
            code_hint=code_hint(code),
            grants=grants,
            max_uses=body.max_uses,
            used_count=0,
            enabled=True,
            expires_at=expires_at,
            note=body.note,
            created_by=owner.id,
        )
        db.add(row)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            continue
        await db.refresh(row)
        record_audit(db, request, owner, "redeem_code.create", "redeem_code", row.id, after=_code_audit_view(row))
        await db.commit()
        view = _code_view(row)
        view["code"] = code
        return view
    raise HTTPException(status_code=500, detail="redeem_code_generation_failed")


@router.get("/redeem-codes")
async def list_redeem_codes(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    size = min(max(limit, 1), 100)
    stmt = select(RedeemCode)
    cursor_id = _parse_cursor(cursor)
    if cursor_id is not None:
        stmt = stmt.where(RedeemCode.id > cursor_id)
    rows = list(
        (await db.execute(stmt.order_by(RedeemCode.id).limit(size + 1))).scalars().all()
    )
    has_more = len(rows) > size
    rows = rows[:size]
    return {
        "items": [_code_view(row) for row in rows],
        "nextCursor": str(rows[-1].id) if has_more and rows else None,
    }


@router.patch("/redeem-codes/{code_id}")
async def update_redeem_code(
    code_id: int,
    body: RedeemCodePatch,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(RedeemCode, code_id, with_for_update=True)
    if row is None:
        raise HTTPException(status_code=404, detail="redeem_code_not_found")
    fields = body.model_dump(exclude_unset=True)
    before = _code_audit_view(row)
    if "enabled" in fields and fields["enabled"] is not None:
        row.enabled = bool(fields["enabled"])
    if "note" in fields:
        row.note = fields["note"]
    record_audit(db, request, owner, "redeem_code.patch", "redeem_code", row.id, before=before, after=_code_audit_view(row))
    await db.commit()
    return _code_view(row)


@router.get("/users")
async def list_users(
    q: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    size = min(max(limit, 1), 100)
    stmt = select(User)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                User.username.ilike(like),
                User.email.ilike(like),
                User.authentik_uid.ilike(like),
            )
        )
    cursor_id = _parse_cursor(cursor)
    if cursor_id is not None:
        stmt = stmt.where(User.id > cursor_id)
    rows = list((await db.execute(stmt.order_by(User.id).limit(size + 1))).scalars().all())
    has_more = len(rows) > size
    rows = rows[:size]
    ids = [user.id for user in rows]
    grants = await active_grants_for(db, ids)
    quotas = await _quota_map(db, ids)
    items = [
        _user_view(
            user,
            merged_plan(user.plan or "free", grants.get(user.id, [])),
            quotas.get(user.id),
        )
        for user in rows
    ]
    return {
        "items": items,
        "nextCursor": str(rows[-1].id) if has_more and rows else None,
    }


@router.get("/users/{user_id}")
async def user_detail(
    user_id: int,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    user = await _target(db, user_id)
    group_plan = user.plan or "free"
    merged = await effective_plan(db, user_id, group_plan)
    snap = await quota_service.snapshot(db, user_id, merged)
    period, start, end = _period_range(None)
    usage = (
        await db.execute(
            select(
                func.count().label("calls"),
                func.coalesce(func.sum(AiUsageLog.units), 0).label("units"),
            ).where(
                AiUsageLog.user_id == user_id,
                AiUsageLog.created_at >= start,
                AiUsageLog.created_at < end,
            )
        )
    ).one()
    key_count = await db.scalar(
        select(func.count()).select_from(AiApiKey).where(AiApiKey.user_id == user_id)
    )
    usage_store = await storage_quota.storage_usage(db, user_id)
    quotas = await _quota_map(db, [user_id])
    view = _user_view(user, merged, quotas.get(user_id))
    grants = await active_grants(db, user_id)
    view.update(
        {
            "fuel": snap["fuel"],
            "storage": {
                "usedBytes": storage_quota.total_bytes(usage_store),
                "limitBytes": storage_quota.storage_limit_bytes(merged),
            },
            "usage": {
                "period": period,
                "calls": int(usage.calls),
                "units": int(usage.units),
            },
            "apiKeyCount": int(key_count or 0),
            "grants": [grant_view(grant) for grant in grants],
            "redemptions": await _recent_redemptions(db, user_id, 10),
        }
    )
    return view


@router.put("/users/{user_id}/quota/limit")
async def set_quota_limit(
    user_id: int,
    body: LimitIn,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    user = await _target(db, user_id)
    merged = await effective_plan(db, user_id, user.plan or "free")
    try:
        return await quota_service.set_user_limit(
            db, user_id, body.limit, merged, audit=quota_audit(db, request, owner, "quota.limit", user_id),
        )
    except quota_service.QuotaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code) from None


@router.post("/users/{user_id}/quota/reset")
async def reset_quota(
    user_id: int,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    user = await _target(db, user_id)
    merged = await effective_plan(db, user_id, user.plan or "free")
    return await quota_service.reset_used(db, user_id, merged, audit=quota_audit(db, request, owner, "quota.reset", user_id))


@router.put("/users/{user_id}/plan")
async def set_user_plan(
    user_id: int,
    body: PlanIn,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    user = await _target(db, user_id)
    if body.plan not in ("free", "premium", "ultra"):
        raise HTTPException(status_code=422, detail="invalid_plan")
    expires_at = _parse_expires(body.expires_at)
    before_plan = await effective_plan(db, user_id, user.plan or "free")
    previous = (await db.scalars(select(UserPlanGrant).where(
        UserPlanGrant.user_id == user_id, UserPlanGrant.source == "manual",
    ).order_by(UserPlanGrant.id))).all()
    before = {"manualGrants": [{"plan": row.plan, "expiresAt": _iso(row.expires_at)} for row in previous]}
    await db.execute(
        delete(UserPlanGrant).where(
            UserPlanGrant.user_id == user_id, UserPlanGrant.source == "manual"
        )
    )
    db.add(
        UserPlanGrant(
            user_id=user_id,
            plan=body.plan,
            expires_at=expires_at,
            source="manual",
        )
    )
    await db.flush()
    merged = await effective_plan(db, user_id, user.plan or "free")
    await quota_service.sync_plan_budget(db, user_id, before_plan, merged)
    after = {
        "plan": body.plan,
        "expiresAt": _iso(expires_at),
        "source": "manual",
        "effectivePlan": merged,
    }
    record_audit(db, request, owner, "plan.set", "user", user_id, before=before, after=after)
    await db.commit()
    return after


@router.get("/usage/summary")
async def usage_summary(
    period: str | None = Query(default=None),
    top_n: int = Query(default=10),
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    value, start, end = _period_range(period)
    window = (
        AiUsageLog.created_at >= start,
        AiUsageLog.created_at < end,
    )
    totals = (
        await db.execute(
            select(
                func.count().label("calls"),
                func.coalesce(func.sum(AiUsageLog.units), 0).label("units"),
            ).where(*window)
        )
    ).one()
    units_sum = func.coalesce(func.sum(AiUsageLog.units), 0)
    by_endpoint = (
        await db.execute(
            select(
                AiUsageLog.endpoint.label("endpoint"),
                func.count().label("calls"),
                units_sum.label("units"),
            )
            .where(*window)
            .group_by(AiUsageLog.endpoint)
            .order_by(units_sum.desc(), AiUsageLog.endpoint)
        )
    ).all()
    top_users = (
        await db.execute(
            select(
                AiUsageLog.user_id.label("user_id"),
                User.username.label("username"),
                func.count().label("calls"),
                units_sum.label("units"),
            )
            .join(User, User.id == AiUsageLog.user_id)
            .where(*window)
            .group_by(AiUsageLog.user_id, User.username)
            .order_by(units_sum.desc(), AiUsageLog.user_id)
            .limit(min(max(top_n, 1), 100))
        )
    ).all()
    return {
        "period": value,
        "totals": {"calls": int(totals.calls), "units": int(totals.units)},
        "byEndpoint": [
            {"endpoint": row.endpoint, "calls": int(row.calls), "units": int(row.units)}
            for row in by_endpoint
        ],
        "topUsers": [
            {
                "userId": row.user_id,
                "username": row.username,
                "calls": int(row.calls),
                "units": int(row.units),
            }
            for row in top_users
        ],
    }


@router.get("/content/pending")
async def list_pending_content(
    item_type: str = Query(default="variant", alias="itemType"),
    subject: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    if item_type not in _ITEM_TYPES:
        raise HTTPException(status_code=422, detail="invalid_item_type")
    size = min(max(limit, 1), 100)
    cursor_id = _parse_cursor(cursor)
    if item_type == "variant":
        stmt = select(ContentItem).where(ContentItem.verification_status == "pending")
        if subject:
            stmt = stmt.where(ContentItem.subject == subject)
        if kind:
            stmt = stmt.where(ContentItem.kind == kind)
        if cursor_id is not None:
            stmt = stmt.where(ContentItem.id > cursor_id)
        rows = list(
            (await db.execute(stmt.order_by(ContentItem.id).limit(size + 1))).scalars().all()
        )
        has_more = len(rows) > size
        rows = rows[:size]
        return {
            "items": [_variant_queue_view(row) for row in rows],
            "nextCursor": str(rows[-1].id) if has_more and rows else None,
        }
    stmt = select(WritingMaterial).where(
        WritingMaterial.verification == "unverified",
        WritingMaterial.origin == "ai",
    )
    if kind:
        stmt = stmt.where(WritingMaterial.kind == kind)
    if cursor_id is not None:
        stmt = stmt.where(WritingMaterial.id > cursor_id)
    rows = list(
        (await db.execute(stmt.order_by(WritingMaterial.id).limit(size + 1))).scalars().all()
    )
    has_more = len(rows) > size
    rows = rows[:size]
    return {
        "items": [_material_queue_view(row) for row in rows],
        "nextCursor": str(rows[-1].id) if has_more and rows else None,
    }


@router.patch("/content/{item_type}/{item_id}/review")
async def review_content_item(
    item_type: str,
    item_id: int,
    body: ContentReviewIn,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    return await review_content(
        db, request, owner, item_type, item_id, body.decision,
        note=body.note, expected_version=body.expected_version,
    )


@router.patch("/content/variants/{item_id}/verification", summary="Owner manual review of a variant")
async def verify_variant(
    item_id: int,
    body: VariantVerificationIn,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    if body.status not in _VERIFICATION_VALUES:
        raise HTTPException(status_code=422, detail="invalid_status")
    await review_content(
        db, request, owner, "variant", item_id,
        "retain" if body.status == "verified" else "remove",
        note=body.note, expected_version=body.expected_version, legacy=True,
    )
    return {"id": item_id, "verificationStatus": body.status}


@router.patch("/content/materials/{item_id}/verification", summary="Owner manual review of a material")
async def verify_material(
    item_id: int,
    body: MaterialVerificationIn,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    if body.status not in _VERIFICATION_VALUES:
        raise HTTPException(status_code=422, detail="invalid_status")
    await review_content(
        db, request, owner, "material", item_id,
        "retain" if body.status == "verified" else "remove",
        note=body.note, expected_version=body.expected_version, legacy=True,
    )
    return {"id": item_id, "verification": body.status, "note": body.note}


@router.get("/status")
async def system_status(
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    ai = ai_settings()
    default_model = await registry.resolve_default_model(db, plan=owner.plan)
    counts = {"pending": 0, "running": 0, "done": 0, "failed": 0}
    rows = (
        await db.execute(select(Job.status, func.count()).group_by(Job.status))
    ).all()
    for status_value, total in rows:
        if status_value in counts:
            counts[status_value] = int(total)
    last_done = await db.scalar(
        select(func.max(Job.updated_at)).where(Job.status == "done")
    )
    return {
        "version": _version(),
        "ai": {
            "upstreamConfigured": await providers.upstream_configured(),
            "defaultModel": default_model or "",
            "ocrMode": ai.ocr_mode,
            "ocrEngine": await _ocr_engine(db, owner.plan),
        },
        "idempotencyStore": idempotency.store_kind(),
        "rateLimitStore": billing.rate_store_kind(),
        "jobs": {**counts, "lastDoneAt": _iso(as_utc(last_done)) if last_done else None},
    }


def _storage_root() -> Path:
    return Path(settings.storage_dir).expanduser()


def _scan_storage(root: Path) -> tuple[int, dict[str, int]]:
    scanned = 0
    files: dict[str, int] = {}
    if not root.is_dir():
        return scanned, files
    for path in root.iterdir():
        if not _STORAGE_FILENAME_RE.match(path.name):
            continue
        try:
            if not path.is_file():
                continue
            size = path.stat().st_size
        except OSError:
            continue
        scanned += 1
        files[path.name] = size
    return scanned, files


def _remove_orphans(root: Path, files: dict[str, int]) -> tuple[int, int]:
    removed_count = 0
    removed_bytes = 0
    for name, size in files.items():
        try:
            (root / name).unlink(missing_ok=True)
        except OSError:
            continue
        removed_count += 1
        removed_bytes += size
    return removed_count, removed_bytes


@router.post("/storage/gc")
async def storage_gc(
    request: Request,
    body: StorageGcIn | None = None,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    dry_run = True if body is None else bool(body.dry_run)
    root = _storage_root()
    scanned, files = await asyncio.to_thread(_scan_storage, root)
    known = {
        name for name in (await db.execute(select(Asset.filename))).scalars().all() if name
    }
    orphans = {name: size for name, size in files.items() if name not in known}
    orphan_bytes = sum(orphans.values())
    blob_ids = set((await db.execute(select(AssetBlob.asset_id))).scalars().all())
    asset_ids = set((await db.execute(select(Asset.id))).scalars().all())
    missing_blobs = len(asset_ids - blob_ids)
    result = {
        "dryRun": dry_run,
        "scannedFiles": scanned,
        "orphanCount": len(orphans),
        "orphanBytes": orphan_bytes,
        "removedCount": 0,
        "removedBytes": 0,
        "missingBlobCount": missing_blobs,
    }
    if not dry_run:
        log = record_audit(db, request, owner, "storage.gc", "storage", "orphan_files", after={**result, "state": "started"})
        await db.commit()
        if orphans:
            result["removedCount"], result["removedBytes"] = await asyncio.to_thread(_remove_orphans, root, orphans)
        log.after = {**result, "state": "completed"}
        await db.commit()
    return result
