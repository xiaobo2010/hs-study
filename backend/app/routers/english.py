from datetime import datetime, timedelta, timezone
from hashlib import sha256
from heapq import nsmallest
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import quota
from app.core.deps import CurrentUser, apply_cursor, apply_user_scope, get_current_user
from app.db.engine import get_db
from app.models import (
    ContentItem,
    User,
    UserProfile,
    VocabState,
    Word,
    WritingVersion,
    WritingWork,
)
from app.routers.jobs import create_job
from app.routers.today import TZ, clear_today_cache
from app.schemas.chinese import WritingVersionOut, WritingWorkOut
from app.schemas.english import (
    DEFAULT_WORD_BOOK,
    WORD_BOOKS,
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

DEFAULT_DAILY_NEW_WORDS = 20


def _english_scope(profile: UserProfile | None) -> dict:
    scopes = (profile.subject_scopes or {}) if profile else {}
    english = scopes.get("english")
    return english if isinstance(english, dict) else {}


def _current_word_book(english: dict) -> str:
    book_id = english.get("wordBook")
    return book_id if isinstance(book_id, str) and book_id in WORD_BOOKS else DEFAULT_WORD_BOOK


async def _lock_word_session(db: AsyncSession, user_id: int) -> None:
    if db.get_bind().dialect.name == "sqlite":
        await db.execute(
            update(User).where(User.id == user_id).values(last_login_at=User.last_login_at)
        )
    else:
        await db.execute(select(User.id).where(User.id == user_id).with_for_update())


async def _remaining_new_words(db: AsyncSession, user_id: int, english: dict, day: str) -> int:
    daily = english.get("dailyNewWords")
    if type(daily) is not int or daily < 0:
        daily = DEFAULT_DAILY_NEW_WORDS
    if daily == 0:
        return 0
    pending_new = VocabState.due_at.is_(None) & (
        func.coalesce(VocabState.fsrs_state["reps"].as_integer(), 0) == 0
    )
    used = await db.scalar(
        select(func.count())
        .select_from(VocabState)
        .where(
            VocabState.user_id == user_id,
            or_(
                pending_new,
                VocabState.fsrs_state["introduced_on"].as_string() == day,
                VocabState.fsrs_state["first_attempt_on"].as_string() == day,
            ),
        )
    )
    return max(0, daily - (used or 0))


async def _unseen_words(db: AsyncSession, user_id: int, book_id: str, limit: int) -> list[Word]:
    seen = select(VocabState.id).where(
        VocabState.user_id == user_id, VocabState.word_id == Word.id
    ).exists()
    candidates = (
        await db.execute(select(Word.id, Word.headword).where(Word.level == book_id, ~seen))
    ).all()
    selected = nsmallest(
        limit,
        candidates,
        key=lambda row: (sha256(f"{user_id}:{row.headword}".encode()).digest(), row.id),
    )
    ids = [row.id for row in selected]
    if not ids:
        return []
    words = {word.id: word for word in await db.scalars(select(Word).where(Word.id.in_(ids)))}
    return [words[word_id] for word_id in ids if word_id in words]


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
    if not cursor:
        await _lock_word_session(db, user.id)
    limit = min(max(limit, 1), 100)
    now = datetime.now(timezone.utc)
    stmt = apply_user_scope(
        select(VocabState, Word).join(Word, VocabState.word_id == Word.id),
        VocabState,
        user,
    ).where((VocabState.due_at.is_(None)) | (VocabState.due_at <= now))
    stmt = apply_cursor(stmt, VocabState, cursor, limit)
    rows = (await db.execute(stmt)).all()
    result = [_word_out(word, state) for state, word in rows]
    if cursor or len(result) == limit:
        return result
    english = _english_scope(await db.get(UserProfile, user.id))
    day = now.astimezone(TZ).date().isoformat()
    remaining = await _remaining_new_words(db, user.id, english, day)
    if remaining:
        words = await _unseen_words(
            db, user.id, _current_word_book(english), min(remaining, limit - len(result))
        )
        if words:
            states = [
                VocabState(user_id=user.id, word_id=word.id, fsrs_state={"introduced_on": day}, lapses=0)
                for word in words
            ]
            db.add_all(states)
            result.extend(_word_out(word, state) for word, state in zip(words, states, strict=True))
            await db.commit()
            clear_today_cache(user.id)
    return result


@router.get("/words/books", response_model=list[WordBookOut])
async def word_books(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WordBookOut]:
    profile = await db.get(UserProfile, user.id)
    current = _current_word_book(_english_scope(profile))
    result: list[WordBookOut] = []
    for book_id, name in WORD_BOOKS.items():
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
    if payload.book_id not in WORD_BOOKS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="invalid_word_book")
    await _lock_word_session(db, user.id)
    profile = await db.get(UserProfile, user.id)
    if profile is None:
        profile = UserProfile(user_id=user.id)
        db.add(profile)
    scopes = dict(profile.subject_scopes or {})
    english = dict(_english_scope(profile))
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
    await _lock_word_session(db, user.id)
    word = await db.get(Word, payload.word_id)
    if word is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="word_not_found")
    stmt = apply_user_scope(select(VocabState), VocabState, user).where(VocabState.word_id == word.id)
    state = (await db.execute(stmt)).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    day = now.astimezone(TZ).date().isoformat()
    if state is None:
        english = _english_scope(await db.get(UserProfile, user.id))
        if not await _remaining_new_words(db, user.id, english, day):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="daily_new_word_limit")
        state = VocabState(user_id=user.id, word_id=word.id, fsrs_state={}, lapses=0)
        db.add(state)
    # 简单间隔重复策略（非 FSRS）：答对按 2^reps 天递增（上限 60 天），答错次日重访。
    # 历史字段名 fsrs_state 沿用数据库列名，仅存放调度计数，不代表 FSRS 算法。
    sched = dict(state.fsrs_state or {})
    if not sched.get("reps"):
        sched["first_attempt_on"] = day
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
            .where(
                ContentItem.subject == "english", ContentItem.kind == kind,
                ContentItem.verification_status != "failed",
                or_(ContentItem.created_by.is_(None), ContentItem.created_by == user.id),
            )
            .order_by(ContentItem.id)
            .limit(min(max(limit, 1), 100))
        )
        return list((await db.execute(stmt)).scalars().all())

    async def latest_item(kind: str) -> list[ContentItem]:
        stmt = (
            select(ContentItem)
            .where(
                ContentItem.subject == "english", ContentItem.kind == kind,
                ContentItem.verification_status != "failed",
                or_(ContentItem.created_by.is_(None), ContentItem.created_by == user.id),
            )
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
        ContentItem.verification_status != "failed",
        or_(ContentItem.created_by.is_(None), ContentItem.created_by == user.id),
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
        ContentItem.subject == "english", ContentItem.kind == "writing_prompt",
        ContentItem.verification_status != "failed",
        or_(ContentItem.created_by.is_(None), ContentItem.created_by == user.id),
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
