from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, get_current_user
from app.db.engine import get_db
from app.schemas.math_bank import contract_json_schema
from app.schemas.math_intake import (
    DraftApplyIn,
    DraftClaimIn,
    DraftCreateIn,
    DraftUpdateIn,
    DraftVersionIn,
)
from app.services import math_intake

router = APIRouter(prefix="/math/intake", tags=["math"])


def _error(exc: math_intake.MathIntakeError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.code)


@router.get("/contract")
async def read_contract(
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    return {"schema": contract_json_schema(), "rules": math_intake.contract_rules()}


@router.get("/drafts")
async def list_drafts(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return {"items": await math_intake.list_drafts(db, user)}


@router.post("/drafts", status_code=status.HTTP_201_CREATED)
async def create_draft(
    body: DraftCreateIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await math_intake.create_draft(
            db,
            user,
            title=body.title,
            revision=body.revision,
            records=body.records,
            capture_ids=body.capture_ids,
            notes=body.notes,
            origin=body.origin,
        )
    except math_intake.MathIntakeError as exc:
        raise _error(exc) from None


@router.get("/drafts/{draft_id}")
async def read_draft(
    draft_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await math_intake.read_draft(db, user, draft_id)
    except math_intake.MathIntakeError as exc:
        raise _error(exc) from None


@router.patch("/drafts/{draft_id}")
async def update_draft(
    draft_id: int,
    body: DraftUpdateIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    provided = body.model_dump(exclude_unset=True)
    expected_version = provided.pop("expected_version")
    try:
        return await math_intake.update_draft(
            db,
            user,
            draft_id,
            expected_version=expected_version,
            **provided,
        )
    except math_intake.MathIntakeError as exc:
        raise _error(exc) from None


@router.post("/drafts/{draft_id}/submit")
async def submit_draft(
    draft_id: int,
    body: DraftVersionIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await math_intake.submit_draft(
            db, user, draft_id, expected_version=body.expected_version
        )
    except math_intake.MathIntakeError as exc:
        raise _error(exc) from None


@router.post("/drafts/{draft_id}/withdraw")
async def withdraw_submission(
    draft_id: int,
    body: DraftVersionIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await math_intake.withdraw_submission(
            db, user, draft_id, expected_version=body.expected_version
        )
    except math_intake.MathIntakeError as exc:
        raise _error(exc) from None


@router.post("/drafts/{draft_id}/preview")
async def preview_draft(
    draft_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await math_intake.preview_draft(db, user, draft_id)
    except math_intake.MathIntakeError as exc:
        raise _error(exc) from None


@router.get("/submissions")
async def list_submissions(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return {"items": await math_intake.list_submissions(db, user)}
    except math_intake.MathIntakeError as exc:
        raise _error(exc) from None


@router.post("/submissions/{draft_id}/claim")
async def claim_submission(
    draft_id: int,
    body: DraftClaimIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await math_intake.claim_submission(db, user, draft_id)
    except math_intake.MathIntakeError as exc:
        raise _error(exc) from None


@router.post("/drafts/{draft_id}/apply")
async def apply_draft(
    draft_id: int,
    body: DraftApplyIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await math_intake.apply_draft(
            db,
            user,
            draft_id,
            expected_version=body.expected_version,
            preview_token=body.preview_token,
            confirm_revision=body.confirm_revision,
        )
    except math_intake.MathIntakeError as exc:
        raise _error(exc) from None
