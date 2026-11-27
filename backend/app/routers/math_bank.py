"""Public gaokao math bank: browse, question detail and attempts.

Mounted at ``/api/v1/math/bank``.  All rows come from the managed public bank
(``source_type="bank"``, ``created_by IS NULL``, ``source_key LIKE
"gaokao-math:%"``); private/user content never appears here.

``answer`` and ``explanation`` are withheld from browse/detail and only travel
with an attempt response (i.e. after submission).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, apply_user_scope, get_current_user
from app.db.engine import get_db
from app.models import Attempt, ContentItem
from app.schemas.math_bank_api import (
    AttemptIn,
    AttemptOut,
    PapersOut,
    QuestionDetailOut,
    QuestionListItemOut,
    QuestionListOut,
)
from app.services import math_bank

router = APIRouter(prefix="/math/bank", tags=["math"])


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail="bank_question_not_found"
    )


async def _load_public_question(db: AsyncSession, source_key: str) -> ContentItem:
    item = await db.scalar(
        math_bank.public_bank_query().where(ContentItem.source_key == source_key)
    )
    if item is None or not math_bank.browsable(item):
        raise _not_found()
    return item


@router.get("/papers", response_model=PapersOut)
async def list_papers(
    include_pending: bool = Query(default=True),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PapersOut:
    papers = await math_bank.papers(db, include_pending=include_pending)
    return PapersOut.model_validate({"papers": papers})


@router.get("/questions", response_model=QuestionListOut)
async def list_questions(
    year: list[int] | None = Query(default=None),
    paper: str | None = Query(default=None),
    question_format: list[str] | None = Query(default=None),
    difficulty: int | None = Query(default=None, ge=1, le=3),
    knowledge_point_id: int | None = Query(default=None, gt=0),
    has_figure: bool | None = Query(default=None),
    needs_review: bool | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    include_pending: bool = Query(default=True),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> QuestionListOut:
    formats = question_format
    if formats:
        unknown = [value for value in formats if value not in math_bank.QUESTION_FORMATS]
        if unknown:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="invalid_question_format",
            )
    try:
        items, next_cursor = await math_bank.list_questions(
            db,
            years=year,
            paper=paper,
            formats=formats,
            difficulty=difficulty,
            knowledge_point_id=knowledge_point_id,
            has_figure=has_figure,
            needs_review=needs_review,
            cursor=cursor,
            limit=limit,
            include_pending=include_pending,
        )
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="invalid_cursor"
        ) from None
    return QuestionListOut.model_validate(
        {
            "items": [QuestionListItemOut.model_validate(math_bank.list_item(item)) for item in items],
            "next_cursor": next_cursor,
        }
    )


@router.get("/questions/{source_key}", response_model=QuestionDetailOut)
async def read_question(
    source_key: str,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> QuestionDetailOut:
    item = await _load_public_question(db, source_key)
    return QuestionDetailOut.model_validate(math_bank.detail(item))


def _attempt_payload(attempt: Attempt, item: ContentItem | None) -> dict:
    raw = attempt.raw_answer if isinstance(attempt.raw_answer, dict) else {}
    result = raw.get("result") if isinstance(raw.get("result"), dict) else {}
    expected = math_bank.answer_payload(item) if item is not None else result.get("expected")
    explanation = (
        math_bank.explanation_payload(item) if item is not None else result.get("explanation")
    )
    return {
        "attempt_id": attempt.id,
        "source_key": item.source_key if item is not None else result.get("source_key"),
        "question_format": (
            math_bank.question_format(item)
            if item is not None
            else result.get("question_format")
        ),
        "verification_status": (
            item.verification_status if item is not None else result.get("verification_status")
        ),
        "correct": result.get("correct"),
        "self_assessed_correct": result.get("self_assessed_correct"),
        "detail": result.get("detail"),
        "score": result.get("score"),
        "max_score": result.get("max_score"),
        "score_status": result.get("score_status", "none"),
        "rule": result.get("rule") or {"strategy": None, "known": False, "method": None},
        "expected": expected,
        "explanation": explanation,
        "submitted_answer": result.get("submitted") or raw.get("answer"),
        "created_at": attempt.created_at,
    }


def _grading_error(exc: Exception) -> HTTPException:
    if isinstance(exc, math_bank.BankAnswerKindMismatch):
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="bank_answer_kind_mismatch"
        )
    if isinstance(exc, math_bank.BankSelfScoreOutOfRange):
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="bank_self_score_out_of_range",
        )
    if isinstance(exc, math_bank.BankSelfScoreWithoutMax):
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="bank_self_score_without_max",
        )
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="bank_answer_invalid"
    )


@router.post("/attempts", response_model=AttemptOut)
async def submit_attempt(
    payload: AttemptIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AttemptOut:
    item = await _load_public_question(db, payload.source_key)
    if not math_bank.answerable(item):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="bank_question_not_answerable",
        )

    submitted = payload.answer.model_dump(exclude_none=True)
    try:
        result = math_bank.grade_answer(item, submitted)
    except (math_bank.BankAnswerInvalid, math_bank.BankAnswerKindMismatch,
            math_bank.BankSelfScoreOutOfRange, math_bank.BankSelfScoreWithoutMax) as exc:
        raise _grading_error(exc) from None

    correct = result.get("correct")
    attempt = Attempt(
        user_id=user.id,
        content_item_id=item.id,
        raw_answer={
            "answer": submitted,
            "result": {
                **result,
                "source_key": item.source_key,
                "question_format": math_bank.question_format(item),
                "verification_status": item.verification_status,
            },
        },
        correct=correct,
        hint_used=False,
        duration_s=payload.duration_s,
        error_tags=["bank_wrong"] if correct is False else [],
    )
    db.add(attempt)
    await db.commit()
    await db.refresh(attempt)
    data = math_bank.snapshot(attempt.id, item, result)
    data["created_at"] = attempt.created_at
    return AttemptOut.model_validate(data)


@router.get("/attempts/{attempt_id}", response_model=AttemptOut)
async def read_attempt(
    attempt_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AttemptOut:
    stmt = apply_user_scope(select(Attempt), Attempt, user).where(Attempt.id == attempt_id)
    attempt = (await db.execute(stmt)).scalar_one_or_none()
    if attempt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="attempt_not_found"
        )
    item = None
    if attempt.content_item_id is not None:
        item = await db.get(ContentItem, attempt.content_item_id)
    return AttemptOut.model_validate(_attempt_payload(attempt, item))
