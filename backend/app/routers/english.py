from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import quota
from app.core.deps import CurrentUser, apply_cursor, apply_user_scope, get_current_user
from app.db.engine import get_db
from app.models import (
    ContentItem,
    UserProfile,
    VocabState,
    Word,
    WritingVersion,
    WritingWork,
)
from app.routers.jobs import create_job
from app.routers.today import clear_today_cache
from app.schemas.chinese import WritingVersionOut, WritingWorkOut
from app.schemas.chinese import WritingVersionOut, WritingWorkOut
from app.schemas.english import (
    ChoiceQuestionOut,
    ClozeQuestionOut,
    ClozeSetOut,
    EnglishPracticeGenerateIn,
    GrammarBlankOut,
    GrammarClozeBlankOut,
    GrammarClozeSetOut,
    PracticeSetOut,
    PracticeSubmitDetail,
    PracticeSubmitIn,
    PracticeSubmitOut,
    ReadingSetOut,
    WordAttemptIn,
    WordAttemptOut,
    WordBookOut,
    WordBookUpdateIn,
    WordBookUpdateOut,
    WordOut,
    WritingFrameworkReviewIn,
    WritingFrameworkStepOut,
    WritingSubmitIn,
    WritingTaskOut,
)
from app.schemas.jobs import JobAccepted
from app.workers.english import EXERCISE_PROMPT_VERSION

router = APIRouter(prefix="/english", tags=["english"])

DEFAULT_WORD_BOOK = "gaokao-3500"
WORD_BOOKS = ((DEFAULT_WORD_BOOK, "高考考纲 3500 词"),)


def _word_out(word: Word, state: VocabState) -> WordOut:
    definitions = word.definitions or []
    first = definitions[0] if definitions else {}
    example = word.example or {}
    return WordOut(
        id=str(word.id),
        word=word.headword,
        phonetic=word.phonetic,
        pos=first.get("pos"),
        meaning=first.get("meaning", ""),
        example=example.get("en"),
        example_zh=example.get("zh"),
        collocation=(word.collocations or [None])[0],
        is_new=(state.fsrs_state or {}).get("reps", 0) == 0,
    )


def _work_out(work: WritingWork, versions: list[WritingVersion]) -> WritingWorkOut:
    return WritingWorkOut(
        id=work.id,
        subject=work.subject,
        work_type=work.work_type,
        title=work.title,
        created_at=work.created_at,
        versions=[WritingVersionOut.model_validate(version) for version in versions],
    )


async def _load_versions(db: AsyncSession, work_ids: list[int]) -> dict[int, list[WritingVersion]]:
    if not work_ids:
        return {}
    rows = (
        await db.execute(
            select(WritingVersion)
            .where(WritingVersion.work_id.in_(work_ids))
            .order_by(WritingVersion.version_no)
        )
    ).scalars().all()
    grouped: dict[int, list[WritingVersion]] = {}
    for version in rows:
        grouped.setdefault(version.work_id, []).append(version)
    return grouped


@router.get("/words/queue", response_model=list[WordOut])
async def words_queue(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WordOut]:
    now = datetime.now(timezone.utc)
    state_count = await db.scalar(
        select(func.count()).select_from(VocabState).where(VocabState.user_id == user.id)
    )
    if not state_count:
        batch = max(limit, 20)
        first_words = (await db.scalars(select(Word).order_by(Word.id).limit(batch))).all()
        if first_words:
            db.add_all(
                VocabState(user_id=user.id, word_id=word.id, fsrs_state={}, lapses=0)
                for word in first_words
            )
            await db.commit()
    stmt = apply_user_scope(
        select(VocabState, Word).join(Word, VocabState.word_id == Word.id),
        VocabState,
        user,
    ).where((VocabState.due_at.is_(None)) | (VocabState.due_at <= now))
    stmt = apply_cursor(stmt, VocabState, cursor, limit)
    rows = (await db.execute(stmt)).all()
    return [_word_out(word, state) for state, word in rows]


@router.get("/words/books", response_model=list[WordBookOut])
async def word_books(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WordBookOut]:
    profile = await db.get(UserProfile, user.id)
    scopes = (profile.subject_scopes or {}) if profile else {}
    current = (scopes.get("english") or {}).get("wordBook") or DEFAULT_WORD_BOOK
    result: list[WordBookOut] = []
    for book_id, name in WORD_BOOKS:
        count = await db.scalar(
            select(func.count()).select_from(Word).where(Word.level == book_id)
        )
        result.append(
            WordBookOut(
                id=book_id,
                name=name,
                word_count=int(count or 0),
                current=book_id == current,
            )
        )
    return result


@router.put("/words/book", response_model=WordBookUpdateOut)
async def update_word_book(
    payload: WordBookUpdateIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WordBookUpdateOut:
    profile = await db.get(UserProfile, user.id)
    if profile is None:
        profile = UserProfile(user_id=user.id)
        db.add(profile)
    scopes = dict(profile.subject_scopes or {})
    english = dict(scopes.get("english") or {})
    english["wordBook"] = payload.book_id
    if payload.daily_new_words is not None:
        english["dailyNewWords"] = payload.daily_new_words
    scopes["english"] = english
    profile.subject_scopes = scopes
    await db.commit()
    await db.refresh(profile)
    return WordBookUpdateOut(
        book_id=payload.book_id,
        daily_new_words=english.get("dailyNewWords"),
    )


@router.post("/words/attempt", response_model=WordAttemptOut)
async def word_attempt(
    payload: WordAttemptIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WordAttemptOut:
    word = await db.get(Word, payload.word_id)
    if word is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="word_not_found")
    stmt = apply_user_scope(select(VocabState), VocabState, user).where(VocabState.word_id == word.id)
    state = (await db.execute(stmt)).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if state is None:
        state = VocabState(user_id=user.id, word_id=word.id, fsrs_state={}, lapses=0)
        db.add(state)
    # 简单间隔重复策略（非 FSRS）：答对按 2^reps 天递增（上限 60 天），答错次日重访。
    # 历史字段名 fsrs_state 沿用数据库列名，仅存放调度计数，不代表 FSRS 算法。
    sched = dict(state.fsrs_state or {})
    sched["reps"] = int(sched.get("reps", 0)) + 1
    if payload.stage is not None:
        sched["stage"] = payload.stage
    if payload.duration_s is not None:
        sched["duration_s"] = payload.duration_s
    sched["last_rating"] = payload.rating if payload.rating is not None else (3 if payload.correct else 1)
    sched["last_attempt_at"] = now.isoformat()
    if payload.correct:
        interval_days = min(2 ** min(sched["reps"], 6), 60)
    else:
        state.lapses += 1
        interval_days = 1
    sched["interval_days"] = interval_days
    state.fsrs_state = sched
    state.due_at = now + timedelta(days=interval_days)
    await db.commit()
    await db.refresh(state)
    clear_today_cache(user.id)
    if sched["reps"] <= 1:
        state_name: Literal["new", "learning", "review"] = "new"
    elif state.lapses > 0:
        state_name = "learning"
    else:
        state_name = "review"
    return WordAttemptOut(word_id=word.id, due_at=state.due_at, state=state_name, lapses=state.lapses)


def _empty_practice_set() -> PracticeSetOut:
    return PracticeSetOut(
        vocab=[],
        grammar=[],
        grammar_cloze=GrammarClozeSetOut(passage="", blanks=[]),
        cloze=ClozeSetOut(passage="", questions=[]),
        reading=ReadingSetOut(passage="", questions=[]),
    )


@router.get("/practice/sets", response_model=PracticeSetOut)
async def practice_sets(
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PracticeSetOut:
    async def list_items(kind: str) -> list[ContentItem]:
        stmt = (
            select(ContentItem)
            .where(ContentItem.subject == "english", ContentItem.kind == kind)
            .order_by(ContentItem.id)
            .limit(min(max(limit, 1), 100))
        )
        return list((await db.execute(stmt)).scalars().all())

    async def latest_item(kind: str) -> list[ContentItem]:
        stmt = (
            select(ContentItem)
            .where(ContentItem.subject == "english", ContentItem.kind == kind)
            .order_by(ContentItem.id.desc())
            .limit(1)
        )
        return list((await db.execute(stmt)).scalars().all())

    items = [
        *await list_items("practice_vocab"),
        *await list_items("practice_grammar"),
        *await latest_item("practice_grammar_cloze"),
        *await latest_item("practice_cloze"),
        *await latest_item("practice_reading"),
    ]
    if not items:
        return _empty_practice_set()
    result = _empty_practice_set()
    for item in items:
        stem = item.stem or {}
        answer = item.answer or {}
        if item.kind == "practice_vocab":
            result.vocab.append(
                ChoiceQuestionOut(
                    id=str(item.id),
                    stem=stem.get("text", ""),
                    options=stem.get("options", []),
                    answer=answer.get("index", 0),
                    explanation=(item.explanation or {}).get("text", ""),
                )
            )
        elif item.kind == "practice_grammar":
            result.grammar.append(
                GrammarBlankOut(
                    id=str(item.id),
                    sentence=stem.get("text", ""),
                    answer=answer.get("text", ""),
                    given=bool(stem.get("given", False)),
                    explanation=(item.explanation or {}).get("text", ""),
                )
            )
        elif item.kind == "practice_grammar_cloze":
            answer_by_no = {
                blank.get("no"): blank
                for blank in (item.answer or {}).get("blanks", [])
                if isinstance(blank, dict)
            }
            result.grammar_cloze = GrammarClozeSetOut(
                passage=stem.get("passage", ""),
                blanks=[
                    GrammarClozeBlankOut(
                        no=blank.get("no", 0),
                        given=blank.get("given"),
                        answer=(answer_by_no.get(blank.get("no")) or {}).get("answer", ""),
                        point=blank.get("point", ""),
                        explanation=(answer_by_no.get(blank.get("no")) or {}).get("explanation", ""),
                    )
                    for blank in stem.get("blanks", [])
                    if isinstance(blank, dict)
                ],
            )
        elif item.kind == "practice_cloze":
            result.cloze = ClozeSetOut(
                passage=stem.get("passage", ""),
                questions=[
                    ClozeQuestionOut(
                        options=question.get("options", []),
                        answer=question.get("answer", 0),
                        explanation=question.get("explanation", ""),
                    )
                    for question in stem.get("questions", [])
                ],
            )
        elif item.kind == "practice_reading":
            result.reading = ReadingSetOut(
                passage=stem.get("passage", ""),
                questions=[
                    ChoiceQuestionOut(
                        id=str(question.get("id", "")),
                        stem=question.get("stem", ""),
                        options=question.get("options", []),
                        answer=question.get("answer", 0),
                        explanation=question.get("explanation", ""),
                    )
                    for question in stem.get("questions", [])
                ],
            )
    return result


@router.post("/practice/submit", response_model=PracticeSubmitOut)
async def practice_submit(
    payload: PracticeSubmitIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PracticeSubmitOut:
    answers = payload.answers
    stmt = select(ContentItem).where(
        ContentItem.subject == "english",
        ContentItem.id.in_([int(key) for key in answers if str(key).isdigit()]),
    )
    items = (await db.execute(stmt)).scalars().all()
    details: list[PracticeSubmitDetail] = []
    wrong_vocab = 0
    wrong = 0
    score = 0
    for item in items:
        expected = (item.answer or {}).get("index", (item.answer or {}).get("text"))
        given = answers.get(str(item.id), answers.get(item.id))
        correct = given == expected
        score += 1 if correct else 0
        if not correct:
            wrong += 1
            if item.kind == "practice_vocab":
                wrong_vocab += 1
        details.append(
            PracticeSubmitDetail(
                id=str(item.id),
                correct=correct,
                expected=expected,
                error_type=(item.explanation or {}).get("errorType"),
            )
        )
    recommended: Literal["repractice", "words"] | None = None
    if items and wrong > 0:
        if wrong * 2 >= len(items):
            recommended = "repractice"
        elif wrong_vocab * 2 > wrong:
            recommended = "words"
    return PracticeSubmitOut(
        score=score,
        total=len(answers),
        details=details,
        recommended_next=recommended,
    )


@router.get("/writing/tasks", response_model=list[WritingTaskOut])
async def writing_tasks(
    task_type: str | None = Query(default=None, alias="type"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WritingTaskOut]:
    stmt = select(ContentItem).where(
        ContentItem.subject == "english", ContentItem.kind == "writing_prompt"
    )
    stmt = apply_cursor(stmt, ContentItem, cursor, limit)
    items = (await db.execute(stmt)).scalars().all()
    result: list[WritingTaskOut] = []
    for item in items:
        stem = item.stem or {}
        if task_type and stem.get("type") != task_type:
            continue
        result.append(
            WritingTaskOut(
                id=str(item.id),
                type=stem.get("type", ""),
                title=stem.get("title", ""),
                intro_zh=stem.get("introZh", ""),
                material=stem.get("material", ""),
                framework=[
                    WritingFrameworkStepOut(
                        label=step.get("label", ""), answer=step.get("answer", "")
                    )
                    for step in stem.get("framework") or []
                ],
            )
        )
    return result


@router.get("/writing/works", response_model=list[WritingWorkOut])
async def writing_works(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WritingWorkOut]:
    stmt = apply_user_scope(select(WritingWork), WritingWork, user).where(
        WritingWork.subject == "english"
    )
    stmt = apply_cursor(stmt, WritingWork, cursor, limit)
    works = (await db.execute(stmt)).scalars().all()
    grouped = await _load_versions(db, [work.id for work in works])
    return [_work_out(work, grouped.get(work.id, [])) for work in works]


@router.get("/writing/works/{work_id}", response_model=WritingWorkOut)
async def writing_work_detail(
    work_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WritingWorkOut:
    stmt = (
        apply_user_scope(select(WritingWork), WritingWork, user)
        .where(WritingWork.subject == "english")
        .where(WritingWork.id == work_id)
    )
    work = (await db.execute(stmt)).scalar_one_or_none()
    if work is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="work_not_found")
    versions = (
        await db.execute(
            select(WritingVersion)
            .where(WritingVersion.work_id == work.id)
            .order_by(WritingVersion.version_no)
        )
    ).scalars().all()
    return _work_out(work, list(versions))


@router.post(
    "/practice/generate", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED
)
async def practice_generate(
    payload: EnglishPracticeGenerateIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JobAccepted:
    allowed, _, _ = await quota.peek(db, user.id, user.plan)
    if not allowed:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="AI_QUOTA_EXCEEDED")
    params = payload.model_dump(by_alias=True)
    kind = (
        "english.grammar_cloze_generate"
        if payload.type == "grammar_cloze"
        else "english.reading_cloze_generate"
    )
    job = await create_job(db, user, kind, params, EXERCISE_PROMPT_VERSION)
    return JobAccepted(job_id=job.id, status=job.status)


@router.post("/writing/framework-review", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED)
async def writing_framework_review(
    payload: WritingFrameworkReviewIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JobAccepted:
    params = payload.model_dump(by_alias=True)
    params["stage"] = "framework"
    job = await create_job(db, user, "english.writing_review", params)
    return JobAccepted(job_id=job.id, status=job.status)


@router.post("/writing/submit", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED)
async def writing_submit(
    payload: WritingSubmitIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JobAccepted:
    params = payload.model_dump(by_alias=True)
    params["stage"] = "submit"
    job = await create_job(db, user, "english.writing_review", params)
    return JobAccepted(job_id=job.id, status=job.status)
