from typing import Literal

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.core.admin_audit import record_audit
from app.models import AdminAuditLog, Job
from app.models.study import ContentItem
from app.models.user import User
from app.models.writing import WritingMaterial
from app.services.library import lock_library_write, lock_resource_write
from app.services.memory_sync import (
    MATERIAL_SOURCE_TYPE,
    delete_source_memory,
    load_source_memory,
    refresh_material_memory_verification,
    sync_material_memory,
)


def review_state(status: str) -> dict:
    return {
        "available": status != "failed",
        "reviewStatus": {"verified": "retained", "failed": "removed"}.get(status, "pending"),
    }


async def review_content(
    db: AsyncSession,
    request: Request,
    owner,
    item_type: str,
    item_id: int,
    decision: Literal["retain", "remove"],
    *,
    note: str | None = None,
    expected_version: int | None = None,
    legacy: bool = False,
) -> dict:
    if item_type not in {"variant", "material"}:
        raise HTTPException(status_code=422, detail="invalid_item_type")
    status = "verified" if decision == "retain" else "failed"
    if item_type == "variant":
        await lock_library_write(db)
        row = await db.get(ContentItem, item_id, with_for_update=True, populate_existing=True)
    else:
        if expected_version is not None:
            raise HTTPException(status_code=422, detail="version_not_supported")
        await lock_resource_write(db, WritingMaterial, 2)
        row = await db.get(WritingMaterial, item_id, with_for_update=True, populate_existing=True)
    if row is None:
        raise HTTPException(status_code=404, detail="content_not_found")
    if item_type == "variant":
        if expected_version is not None and expected_version != row.version:
            raise HTTPException(status_code=409, detail="version_conflict")
        before = {"verificationStatus": row.verification_status, "version": row.version}
        row.verification_status = status
        row.version += 1
        result = {"id": row.id, "verificationStatus": status, "version": row.version}
        target_type = "content_item"
    else:
        before = {"verification": row.verification, "hasNote": bool(row.note)}
        row.verification = status
        row.note = note
        if decision == "remove":
            memory = await load_source_memory(db, row.user_id, MATERIAL_SOURCE_TYPE, row.id)
            before["memoryRevision"] = memory.latest_revision if memory is not None else None
            await delete_source_memory(db, row.user_id, MATERIAL_SOURCE_TYPE, row.id)
        elif before["verification"] == "failed":
            user = await db.get(User, row.user_id)
            memory = await sync_material_memory(db, user, row)
            if memory is not None:
                history = (await db.scalars(select(AdminAuditLog).where(
                    AdminAuditLog.target_type == "writing_material",
                    AdminAuditLog.target_id == str(row.id),
                    AdminAuditLog.action.in_(["content.review", "content.verify"]),
                ))).all()
                previous_revision = max((
                    (log.before or {}).get("memoryRevision") or 0 for log in history
                ), default=0)
                if previous_revision:
                    memory.latest_revision = max(memory.latest_revision, previous_revision + 1)
                    job = await db.scalar(select(Job).where(
                        Job.kind == "memory.index", Job.user_id == row.user_id,
                        Job.params["memoryId"].as_integer() == memory.id,
                    ).order_by(Job.id.desc()).limit(1))
                    if job is not None:
                        job.params = {**job.params, "revision": memory.latest_revision}
        else:
            await refresh_material_memory_verification(db, row.user_id, row)
        result = {"id": row.id, "verification": status, "note": row.note}
        target_type = "writing_material"
    result.update(itemType=item_type, decision=decision, **review_state(status))
    record_audit(
        db, request, owner, "content.verify" if legacy else "content.review", target_type,
        row.id, before=before,
        after={**result, "reviewSource": "owner", "note": note},
    )
    try:
        await db.commit()
    except StaleDataError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="version_conflict") from None
    return result
