from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import quota
from app.core import idempotency, storage
from app.core.deps import CurrentUser, apply_cursor, apply_user_scope, get_current_user
from app.core.idempotency import IdempotencyConflict
from app.db.engine import get_db
from app.models import (
    Attempt,
    ContentItem,
    KnowledgePoint,
    Mastery,
    MathNote,
    Misconception,
    ReviewTask,
)
from app.models.asset import Asset
from app.routers.jobs import create_job
from app.schemas.jobs import JobAccepted
from app.schemas.math import (
    DailyAttemptIn,
    DailyAttemptOut,
    DailyOut,
    DailyProblemOut,
    DiagnoseIn,
    MasteredOut,
    MistakeAttemptIn,
    MistakeAttemptOut,
    MistakeOut,
    SolutionGradeIn,
    VariantAttemptOut,
    VariantGenerateIn,
    VariantOut,
)
from app.schemas.note import MathNoteCreate, MathNoteOut, MathNoteUpdate, to_math_note_out
from app.services.math_answers import answers_equivalent
from app.services.math_daily import select_daily_problem, shanghai_day
from app.services import math_solution
from app.services.memory_chunking import ChunkingError, chunk_memory
from app.services.memory_sync import (
    delete_source_memory,
    memory_quota_response,
    upsert_source_memory,
)
from app.services.today_cache import invalidate as invalidate_today_cache
from app.workers.math import PROMPT_VERSION, VARIANT_KINDS, VARIANT_PROMPT_VERSION, variant_kind

router = APIRouter(prefix="/math", tags=["math"])


@router.get("/daily", response_model=DailyOut)
async def get_daily(
    response: Response,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DailyOut:
    response.headers["Cache-Control"] = "private, no-store"
    day = shanghai_day()
    problem = await select_daily_problem(db, day)
    if problem is None:
        return DailyOut(date=day, problem=None)
    return DailyOut(
        date=day,
        problem=DailyProblemOut(id=problem.id, title=problem.title, stem=problem.stem),
    )


@router.post("/daily/attempt", response_model=DailyAttemptOut)
async def attempt_daily(
    payload: DailyAttemptIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DailyAttemptOut:
    day = shanghai_day()
    if payload.date != day:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="math_daily_date_mismatch")
    problem = await select_daily_problem(db, day)
    if problem is None or problem.id != payload.problem_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="math_daily_problem_not_found"
        )
    return DailyAttemptOut(
        correct=answers_equivalent(problem.expected_answer, payload.answer),
        expected_answer=problem.expected_answer,
        explanation=problem.explanation,
    )


@router.post("/diagnose", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED)
async def diagnose(
    payload: DiagnoseIn,
    user: CurrentUser = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
) -> JobAccepted:
    has_text = bool(payload.text and payload.text.strip())
    if not has_text and payload.image_asset_id is None:
        raise HTTPException(status_code=400, detail="diagnose_requires_text_or_image")
    if payload.image_asset_id is not None:
        asset = await db.scalar(
            select(Asset).where(Asset.id == payload.image_asset_id, Asset.user_id == user.id)
        )
        if asset is None:
            raise HTTPException(status_code=404, detail="asset_not_found")
    allowed, _, _ = await quota.peek(db, user.id, user.plan)
    if not allowed:
        raise HTTPException(status_code=429, detail="AI_QUOTA_EXCEEDED")
    params = payload.model_dump(by_alias=True)
    scope = f"diagnose:{user.id}"
    if idempotency_key:
        try:
            cached = await idempotency.replay(scope, idempotency_key, params)
        except IdempotencyConflict:
            raise HTTPException(status_code=422, detail="idempotency_key_conflict") from None
        if cached is not None:
            return JobAccepted(job_id=cached["jobId"], status=cached["status"])
    job = await create_job(db, user, "math.diagnose", params, PROMPT_VERSION)
    accepted = JobAccepted(job_id=job.id, status=job.status)
    if idempotency_key:
        await idempotency.store(
            scope, idempotency_key, params, {"jobId": job.id, "status": job.status}
        )
    return accepted


@router.post("/solutions/grade", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED)
async def grade_solution(
    payload: SolutionGradeIn,
    user: CurrentUser = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
) -> JobAccepted:
    asset = await db.scalar(
        select(Asset).where(Asset.id == int(payload.answer_asset_id), Asset.user_id == user.id)
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="asset_not_found")
    try:
        math_solution.validate_image(asset.mime, asset.size_bytes)
    except storage.StorageError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code) from None
    allowed, _, _ = await quota.peek(db, user.id, user.plan)
    if not allowed:
        raise HTTPException(status_code=429, detail="AI_QUOTA_EXCEEDED")
    if idempotency_key and payload.idempotency_key and idempotency_key != payload.idempotency_key:
        raise HTTPException(status_code=422, detail="idempotency_key_conflict")
    key = payload.idempotency_key or idempotency_key
    params = payload.model_dump(by_alias=True, exclude={"idempotency_key"})
    scope = f"math.solution_grade:{user.id}"
    if key:
        try:
            cached = await idempotency.replay(scope, key, params)
        except IdempotencyConflict:
            raise HTTPException(status_code=422, detail="idempotency_key_conflict") from None
        if cached is not None:
            return JobAccepted(job_id=cached["jobId"], status=cached["status"])
    job = await create_job(db, user, "math.solution_grade", params, math_solution.PROMPT_VERSION)
    accepted = JobAccepted(job_id=job.id, status=job.status)
    if key:
        await idempotency.store(scope, key, params, {"jobId": job.id, "status": job.status})
    return accepted


@router.post("/variants", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED)
async def generate_variant(
    payload: VariantGenerateIn,
    user: CurrentUser = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
) -> JobAccepted:
    source = await db.scalar(
        select(ContentItem).where(
            ContentItem.id == payload.source_item_id,
            ContentItem.subject == "math",
            ContentItem.kind == "exercise",
            ContentItem.verification_status != "failed",
            or_(ContentItem.created_by == user.id, ContentItem.created_by.is_(None)),
        )
    )
    if source is None:
        raise HTTPException(status_code=404, detail="content_not_found")
    allowed, _, _ = await quota.peek(db, user.id, user.plan)
    if not allowed:
        raise HTTPException(status_code=429, detail="AI_QUOTA_EXCEEDED")
    params = payload.model_dump(by_alias=True)
    scope = f"variant_generate:{user.id}"
    if idempotency_key:
        try:
            cached = await idempotency.replay(scope, idempotency_key, params)
        except IdempotencyConflict:
            raise HTTPException(status_code=422, detail="idempotency_key_conflict") from None
        if cached is not None:
            return JobAccepted(job_id=cached["jobId"], status=cached["status"])
    job = await create_job(db, user, "math.variant_generate", params, VARIANT_PROMPT_VERSION)
    accepted = JobAccepted(job_id=job.id, status=job.status)
    if idempotency_key:
        await idempotency.store(
            scope, idempotency_key, params, {"jobId": job.id, "status": job.status}
        )
    return accepted


def _stem_variant_kind(stem: dict) -> str:
    raw = stem.get("kind")
    if isinstance(raw, str) and raw in VARIANT_KINDS:
        return raw
    return variant_kind(stem.get("label"))


@router.get("/variants", response_model=list[VariantOut])
async def list_variants(
    source_item_id: int | None = Query(default=None, alias="sourceItemId"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[VariantOut]:
    stmt = select(ContentItem).where(
        ContentItem.kind == "exercise",
        ContentItem.source_type == "ai_generated",
        ContentItem.verification_status != "failed",
        or_(ContentItem.created_by == user.id, ContentItem.created_by.is_(None)),
    )
    if source_item_id is None:
        items = (await db.execute(apply_cursor(stmt, ContentItem, cursor, limit))).scalars().all()
    else:
        items = []
        page_cursor = cursor
        while len(items) < limit:
            chunk = (await db.execute(apply_cursor(stmt, ContentItem, page_cursor, 100))).scalars().all()
            if not chunk:
                break
            for item in chunk:
                if (item.stem or {}).get("sourceItemId") == source_item_id:
                    items.append(item)
                    if len(items) == limit:
                        break
            page_cursor = str(chunk[-1].id)
    result: list[VariantOut] = []
    for item in items:
        stem = item.stem or {}
        result.append(
            VariantOut(
                id=str(item.id),
                label=stem.get("label", "变式"),
                stem=stem.get("text", ""),
                hint=stem.get("hint", ""),
                kind=_stem_variant_kind(stem),
                verification_status=item.verification_status,
                source_item_id=stem.get("sourceItemId"),
            )
        )
    return result


@router.get("/mistakes", response_model=list[MistakeOut])
async def list_mistakes(
    knowledge: str | None = Query(default=None),
    error_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MistakeOut]:
    stmt = apply_user_scope(
        select(Attempt, ContentItem)
        .outerjoin(ContentItem, Attempt.content_item_id == ContentItem.id)
        .where(
            Attempt.correct.is_(False),
            or_(ContentItem.id.is_(None), ContentItem.verification_status != "failed"),
        ),
        Attempt,
        user,
    )
    stmt = apply_cursor(stmt, Attempt, cursor, limit)
    rows = (await db.execute(stmt)).all()
    kp_ids = {kp for _, row_item in rows if (kp := _first_kp_id(row_item)) is not None}
    mastered_kp_ids: set[int] = set()
    if kp_ids:
        mastery_rows = (
            await db.scalars(
                select(Mastery).where(
                    Mastery.user_id == user.id, Mastery.knowledge_point_id.in_(kp_ids)
                )
            )
        ).all()
        mastered_kp_ids = {
            row.knowledge_point_id
            for row in mastery_rows
            if (row.evidence or {}).get("manualMastered")
        }
    result: list[MistakeOut] = []
    for attempt, item in rows:
        stem = (item.stem or {}) if item else {}
        knowledge_name = stem.get("knowledge", "")
        tags = attempt.error_tags or []
        if _first_kp_id(item) in mastered_kp_ids:
            mistake_status = "mastered"
        else:
            mistake_status = "learning" if attempt.hint_used else "unmastered"
        if knowledge and knowledge != knowledge_name:
            continue
        if error_type and error_type not in tags:
            continue
        if status_filter and status_filter != mistake_status:
            continue
        if not status_filter and mistake_status == "mastered":
            continue
        result.append(
            MistakeOut(
                id=str(attempt.id),
                stem=stem.get("text", ""),
                knowledge=knowledge_name,
                error_type=tags[0] if tags else "",
                status=mistake_status,
                date=attempt.created_at.date().isoformat(),
                analysis=(item.explanation or {}).get("text", "") if item else "",
            )
        )
    return result


async def _load_mistake_source(
    db: AsyncSession, user: CurrentUser, attempt_id: int
) -> tuple[Attempt, ContentItem | None]:
    stmt = apply_user_scope(select(Attempt), Attempt, user).where(
        Attempt.id == attempt_id, Attempt.correct.is_(False)
    )
    source = (await db.execute(stmt)).scalar_one_or_none()
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="attempt_not_found")
    item = None
    if source.content_item_id is not None:
        item = await db.scalar(select(ContentItem).where(ContentItem.id == source.content_item_id))
        if item is not None and item.verification_status == "failed":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="content_not_found")
    return source, item


def _first_kp_id(item: ContentItem | None) -> int | None:
    if item is None:
        return None
    for kp_id in item.knowledge_point_ids or []:
        if isinstance(kp_id, int):
            return kp_id
    return None


@router.post("/mistakes/{attempt_id}/attempt", response_model=MistakeAttemptOut)
async def attempt_mistake(
    attempt_id: int,
    payload: MistakeAttemptIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MistakeAttemptOut:
    source, item = await _load_mistake_source(db, user, attempt_id)
    expected = None
    if item is not None and isinstance(item.answer, dict):
        expected = item.answer.get("text")
        if expected is None:
            expected = item.answer.get("index")
    correct = answers_equivalent(expected, payload.answer)
    attempt = Attempt(
        user_id=user.id,
        content_item_id=source.content_item_id,
        raw_answer={"answer": payload.answer},
        correct=correct,
        hint_used=bool(payload.hint_used),
        duration_s=payload.duration_s,
        error_tags=[] if correct else ["retry_wrong"],
    )
    db.add(attempt)
    await db.flush()
    new_attempt_id = attempt.id
    kp_id = _first_kp_id(item)
    source_tags = source.error_tags or []
    next_review_at: datetime | None = None
    if not correct:
        if kp_id is not None and source_tags:
            error_type = str(source_tags[0])[:64]
            existing = await db.scalar(
                select(Misconception).where(
                    Misconception.user_id == user.id,
                    Misconception.knowledge_point_id == kp_id,
                    Misconception.error_type == error_type,
                )
            )
            if existing is None:
                db.add(
                    Misconception(
                        user_id=user.id,
                        knowledge_point_id=kp_id,
                        error_type=error_type,
                        count=1,
                    )
                )
            else:
                existing.count = (existing.count or 0) + 1
        next_review_at = datetime.now(timezone.utc) + timedelta(days=1)
        db.add(
            ReviewTask(
                user_id=user.id,
                subject="math",
                content_item_id=source.content_item_id,
                due_at=next_review_at,
                origin="mistake_retrain",
            )
        )
    await db.commit()
    invalidate_today_cache(user.id)
    mastery_level = None
    if kp_id is not None:
        mastery_level = await db.scalar(
            select(Mastery.level).where(
                Mastery.user_id == user.id, Mastery.knowledge_point_id == kp_id
            )
        )
    analysis = ((item.explanation or {}).get("text") or "") if item is not None else ""
    return MistakeAttemptOut(
        attempt_id=new_attempt_id,
        correct=bool(correct),
        mastery=mastery_level,
        next_review_at=next_review_at,
        analysis=analysis,
    )


@router.post("/variants/{item_id}/attempt", response_model=VariantAttemptOut)
async def attempt_variant(
    item_id: int,
    payload: MistakeAttemptIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VariantAttemptOut:
    item = await db.scalar(
        select(ContentItem).where(
            ContentItem.id == item_id,
            ContentItem.subject == "math",
            ContentItem.kind == "exercise",
            ContentItem.source_type == "ai_generated",
            ContentItem.verification_status != "failed",
            ContentItem.created_by == user.id,
        )
    )
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="content_not_found")
    expected = None
    if isinstance(item.answer, dict):
        expected = item.answer.get("text")
        if expected is None:
            expected = item.answer.get("index")
    correct = answers_equivalent(expected, payload.answer)
    attempt = Attempt(
        user_id=user.id,
        content_item_id=item.id,
        raw_answer={"answer": payload.answer},
        correct=correct,
        hint_used=bool(payload.hint_used),
        duration_s=payload.duration_s,
        error_tags=[] if correct else ["variant_wrong"],
    )
    db.add(attempt)
    await db.flush()
    new_attempt_id = attempt.id
    kp_id = _first_kp_id(item)
    next_review_at: datetime | None = None
    if not correct:
        next_review_at = datetime.now(timezone.utc) + timedelta(days=1)
        db.add(
            ReviewTask(
                user_id=user.id,
                subject="math",
                content_item_id=item.id,
                due_at=next_review_at,
                origin="variant_retrain",
            )
        )
    await db.commit()
    invalidate_today_cache(user.id)
    mastery_level = None
    if kp_id is not None:
        mastery_level = await db.scalar(
            select(Mastery.level).where(
                Mastery.user_id == user.id, Mastery.knowledge_point_id == kp_id
            )
        )
    analysis = ((item.explanation or {}).get("text") or "")
    return VariantAttemptOut(
        attempt_id=new_attempt_id,
        correct=bool(correct),
        mastery=mastery_level,
        next_review_at=next_review_at,
        analysis=analysis,
    )


@router.post("/mistakes/{attempt_id}/mastered", response_model=MasteredOut)
async def mastered_mistake(
    attempt_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MasteredOut:
    source, item = await _load_mistake_source(db, user, attempt_id)
    kp_id = _first_kp_id(item)
    if kp_id is not None:
        evidence = {
            "manualMastered": True,
            "at": datetime.now(timezone.utc).isoformat(),
        }
        mastery = await db.scalar(
            select(Mastery).where(
                Mastery.user_id == user.id, Mastery.knowledge_point_id == kp_id
            )
        )
        if mastery is None:
            db.add(
                Mastery(
                    user_id=user.id,
                    knowledge_point_id=kp_id,
                    level=0,
                    evidence=evidence,
                )
            )
        else:
            merged = dict(mastery.evidence or {})
            merged.update(evidence)
            mastery.evidence = merged
    if source.content_item_id is not None:
        await db.execute(
            update(ReviewTask)
            .where(
                ReviewTask.user_id == user.id,
                ReviewTask.content_item_id == source.content_item_id,
                ReviewTask.status == "pending",
            )
            .values(status="done")
        )
    await db.commit()
    invalidate_today_cache(user.id)
    return MasteredOut(
        acknowledged=True,
        note="已记录为辅助信号，掌握判定仍以延时复习作答为准",
    )


NOTE_SOURCE_TYPE = "math_note"


async def _valid_knowledge_code(db: AsyncSession, code: str) -> str:
    exists = await db.scalar(select(KnowledgePoint.id).where(KnowledgePoint.code == code))
    if exists is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="math_note_bad_knowledge_code",
        )
    return code


def _note_memory_metadata(knowledge_code: str) -> dict:
    return {"knowledge_codes": [knowledge_code]}


def _precheck_note_chunks(knowledge_code: str, title: str, content: str) -> None:
    try:
        chunk_memory(
            kind="math_note",
            title=title,
            content=content,
            subject="math",
            metadata=_note_memory_metadata(knowledge_code),
        )
    except ChunkingError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.code
        ) from None


async def _sync_note_memory(db: AsyncSession, user: CurrentUser, note: MathNote) -> None:
    await upsert_source_memory(
        db,
        user,
        kind="math_note",
        subject="math",
        source_type=NOTE_SOURCE_TYPE,
        source_id=note.id,
        title=note.title,
        content=note.content,
        metadata=_note_memory_metadata(note.knowledge_code),
    )


async def _own_note(db: AsyncSession, user: CurrentUser, note_id: int) -> MathNote:
    stmt = apply_user_scope(select(MathNote), MathNote, user).where(MathNote.id == note_id)
    note = (await db.execute(stmt)).scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="math_note_not_found")
    return note


@router.get("/notes", response_model=list[MathNoteOut])
async def list_notes(
    knowledge_code: str | None = Query(default=None, alias="knowledgeCode"),
    keyword: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MathNoteOut]:
    stmt = apply_user_scope(select(MathNote), MathNote, user)
    if knowledge_code:
        stmt = stmt.where(MathNote.knowledge_code == knowledge_code)
    if keyword:
        pattern = f"%{keyword}%"
        stmt = stmt.where(or_(MathNote.title.like(pattern), MathNote.content.like(pattern)))
    stmt = apply_cursor(stmt, MathNote, cursor, limit)
    notes = (await db.execute(stmt)).scalars().all()
    return [to_math_note_out(note) for note in notes]


@router.post("/notes", response_model=MathNoteOut, status_code=status.HTTP_201_CREATED)
async def create_note(
    payload: MathNoteCreate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MathNoteOut:
    await _valid_knowledge_code(db, payload.knowledge_code)
    _precheck_note_chunks(payload.knowledge_code, payload.title, payload.content)
    quota_response = await memory_quota_response(db, user)
    if quota_response is not None:
        return quota_response
    note = MathNote(
        user_id=user.id,
        knowledge_code=payload.knowledge_code,
        title=payload.title,
        content=payload.content,
    )
    db.add(note)
    await db.flush()
    await _sync_note_memory(db, user, note)
    await db.commit()
    await db.refresh(note)
    return to_math_note_out(note)


@router.get("/notes/{note_id}", response_model=MathNoteOut)
async def read_note(
    note_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MathNoteOut:
    note = await _own_note(db, user, note_id)
    return to_math_note_out(note)


@router.patch("/notes/{note_id}", response_model=MathNoteOut)
async def update_note(
    note_id: int,
    payload: MathNoteUpdate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MathNoteOut:
    note = await _own_note(db, user, note_id)
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="math_note_empty_update"
        )

    code_changed = (
        "knowledge_code" in fields and fields["knowledge_code"] != note.knowledge_code
    )
    if code_changed:
        await _valid_knowledge_code(db, fields["knowledge_code"])
        note.knowledge_code = fields["knowledge_code"]
    title_changed = "title" in fields and fields["title"] != note.title
    if title_changed:
        note.title = fields["title"]
    content_changed = "content" in fields and fields["content"] != note.content
    if content_changed:
        note.content = fields["content"]

    if code_changed or title_changed or content_changed:
        _precheck_note_chunks(note.knowledge_code, note.title, note.content)
        await _sync_note_memory(db, user, note)
    await db.commit()
    await db.refresh(note)
    return to_math_note_out(note)


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    note_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    note = await _own_note(db, user, note_id)
    await delete_source_memory(db, user.id, NOTE_SOURCE_TYPE, note.id)
    await db.delete(note)
    await db.commit()
