from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import delete, false, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import registry
from app.models.ai import AiModel, AiModelRating, AiProvider, AiRatingTarget, AiUsageLog


class RatingError(Exception):
    def __init__(self, code: str, status_code: int):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


def _insert(db: AsyncSession):
    return sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert


def target_key(row: AiModel, providers: Sequence[AiProvider]) -> tuple[int, str] | None:
    if row.provider_id is not None:
        return row.provider_id, (row.upstream_name or "").strip() or row.name
    if not (row.upstream_name or "").strip() and len(providers) == 1 and providers[0].enabled:
        return providers[0].id, row.name
    return None


async def ensure_target(
    db: AsyncSession, provider_id: int, upstream_name: str, provider_name: str
) -> AiRatingTarget:
    await db.execute(
        _insert(db)(AiRatingTarget)
        .values(
            provider_id=provider_id,
            upstream_name=upstream_name,
            provider_name_snapshot=provider_name,
        )
        .on_conflict_do_nothing(index_elements=["provider_id", "upstream_name"])
    )
    return (await db.scalars(select(AiRatingTarget).where(
        AiRatingTarget.provider_id == provider_id,
        AiRatingTarget.upstream_name == upstream_name,
    ))).one()


async def model_targets(db: AsyncSession, rows: Sequence[AiModel]) -> dict[str, AiRatingTarget]:
    providers = list((await db.scalars(select(AiProvider))).all())
    names = {provider.id: provider.name for provider in providers}
    keys = {row.name: key for row in rows if (key := target_key(row, providers)) is not None
            and key[0] in names}
    if not keys:
        return {}
    statement = select(AiRatingTarget).where(
        AiRatingTarget.provider_id.in_({key[0] for key in keys.values()}),
        AiRatingTarget.upstream_name.in_({key[1] for key in keys.values()}),
    )
    targets = list((await db.scalars(statement)).all())
    by_key = {(target.provider_id, target.upstream_name): target for target in targets}
    missing = set(keys.values()) - by_key.keys()
    if missing:
        if db.get_bind().dialect.name == "sqlite":
            await db.commit()
        values = [{
            "provider_id": provider_id,
            "upstream_name": upstream_name,
            "provider_name_snapshot": names[provider_id],
        } for provider_id, upstream_name in missing]
        for offset in range(0, len(values), 100):
            await db.execute(_insert(db)(AiRatingTarget).values(values[offset:offset + 100])
                             .on_conflict_do_nothing(index_elements=["provider_id", "upstream_name"]))
        targets = list((await db.scalars(statement)).all())
        by_key = {(target.provider_id, target.upstream_name): target for target in targets}
        await db.commit()
    return {name: by_key[key] for name, key in keys.items()}


async def summaries(db: AsyncSession, user_id: int, target_ids: Sequence[int]) -> dict[int, dict]:
    ids = set(target_ids)
    if not ids:
        return {}
    result = {target_id: {
        "likes": 0, "dislikes": 0, "sample": 0, "myRating": None, "canRate": False,
        "reason": "successful_usage_required",
    } for target_id in ids}
    totals = (await db.execute(select(
        AiModelRating.target_id,
        func.count().filter(AiModelRating.value == 1).label("likes"),
        func.count().filter(AiModelRating.value == -1).label("dislikes"),
    ).where(AiModelRating.target_id.in_(ids)).group_by(AiModelRating.target_id))).all()
    for target_id, likes, dislikes in totals:
        result[target_id].update(likes=int(likes), dislikes=int(dislikes), sample=int(likes + dislikes))
    own = (await db.execute(select(AiModelRating.target_id, AiModelRating.value).where(
        AiModelRating.user_id == user_id, AiModelRating.target_id.in_(ids),
    ))).all()
    for target_id, value in own:
        result[target_id]["myRating"] = "like" if value == 1 else "dislike"
    eligible = (await db.scalars(select(AiUsageLog.rating_target_id).where(
        AiUsageLog.user_id == user_id,
        AiUsageLog.rating_target_id.in_(ids),
        AiUsageLog.status == "success",
        AiUsageLog.has_output.is_(True),
    ).distinct())).all()
    for target_id in eligible:
        result[target_id].update(canRate=True, reason=None)
    return result


async def _available_target(db: AsyncSession, target: AiRatingTarget) -> bool:
    rows = list((await db.scalars(select(AiModel).where(AiModel.enabled.is_(True)))).all())
    providers = list((await db.scalars(select(AiProvider))).all())
    matching = [row for row in rows if target_key(row, providers) == (
        target.provider_id, target.upstream_name
    )]
    if not matching:
        return False
    availability = await registry.model_availability(db, matching)
    return any(availability[row.name][0] for row in matching)


async def put_rating(db: AsyncSession, user_id: int, target_id: int, value: str) -> dict:
    if value not in {"like", "dislike"}:
        raise RatingError("rating_invalid_value", 422)
    if target_id > 2147483647:
        raise RatingError("rating_target_not_found", 404)
    if db.get_bind().dialect.name == "sqlite":
        await db.rollback()
        await db.execute(update(AiRatingTarget).where(false()).values(id=AiRatingTarget.id))
    target = await db.get(AiRatingTarget, target_id)
    if target is None:
        raise RatingError("rating_target_not_found", 404)
    await db.execute(select(AiProvider.id).where(
        AiProvider.id == target.provider_id
    ).with_for_update(read=True))
    if not await _available_target(db, target):
        raise RatingError("rating_target_unavailable", 409)
    eligible = await db.scalar(select(AiUsageLog.id).where(
        AiUsageLog.user_id == user_id,
        AiUsageLog.rating_target_id == target_id,
        AiUsageLog.status == "success",
        AiUsageLog.has_output.is_(True),
    ).limit(1))
    if eligible is None:
        raise RatingError("rating_successful_usage_required", 403)
    numeric = 1 if value == "like" else -1
    await db.execute(_insert(db)(AiModelRating).values(
        user_id=user_id, target_id=target_id, value=numeric,
    ).on_conflict_do_update(
        index_elements=["user_id", "target_id"],
        set_={"value": numeric, "updated_at": func.now()},
        where=AiModelRating.value != numeric,
    ))
    result = (await summaries(db, user_id, [target_id]))[target_id]
    await db.commit()
    return {"targetId": target_id, **{key: result[key] for key in (
        "myRating", "likes", "dislikes", "sample"
    )}}


async def delete_rating(db: AsyncSession, user_id: int, target_id: int) -> None:
    if target_id > 2147483647:
        raise RatingError("rating_target_not_found", 404)
    if await db.get(AiRatingTarget, target_id) is None:
        raise RatingError("rating_target_not_found", 404)
    await db.execute(delete(AiModelRating).where(
        AiModelRating.user_id == user_id, AiModelRating.target_id == target_id,
    ))
    await db.commit()
