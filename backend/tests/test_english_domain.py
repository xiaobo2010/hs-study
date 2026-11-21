import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import (
    ContentItem,
    UserProfile,
    VocabState,
    Word,
    WritingVersion,
    WritingWork,
)
from app.routers import english
from tests.conftest import auth_headers


def _run(coro):
    return asyncio.run(coro)


def seed(*rows):
    async def run():
        async with SessionLocal() as db:
            db.add_all(rows)
            await db.commit()
            return [row.id for row in rows]

    return _run(run())


def fetch(model):
    async def run():
        async with SessionLocal() as db:
            return (await db.execute(select(model))).scalars().all()

    return _run(run())


def test_word_books_count_and_current(client):
    seed(
        Word(headword="abandon", definitions=[{"pos": "v.", "meaning": "放弃"}], level="gaokao-3500"),
        Word(headword="bacterium", definitions=[{"pos": "n.", "meaning": "细菌"}], level="gaokao-3500"),
        Word(headword="curiosity", definitions=[{"pos": "n.", "meaning": "好奇心"}], level="gaokao-3500"),
        Word(headword="serendipity", definitions=[{"pos": "n.", "meaning": "机缘"}], level="cet4"),
    )

    response = client.get("/api/v1/english/words/books", headers=auth_headers())
    assert response.status_code == 200
    books = response.json()
    assert books == [
        {
            "id": "gaokao-3500",
            "name": "高考考纲 3500 词",
            "wordCount": 3,
            "current": True,
        }
    ]


def test_update_word_book_persists_profile(client):
    headers = auth_headers()
    rejected = client.put(
        "/api/v1/english/words/book",
        headers=headers,
        json={"bookId": "cet4", "dailyNewWords": 20},
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "invalid_word_book"
    assert fetch(UserProfile) == []

    updated = client.put(
        "/api/v1/english/words/book",
        headers=headers,
        json={"bookId": "gaokao-3500", "dailyNewWords": 12},
    )
    assert updated.status_code == 200
    assert updated.json() == {"bookId": "gaokao-3500", "dailyNewWords": 12}

    profiles = fetch(UserProfile)
    assert len(profiles) == 1
    assert profiles[0].subject_scopes == {"english": {"wordBook": "gaokao-3500", "dailyNewWords": 12}}
    assert client.get("/api/v1/english/words/books", headers=headers).json()[0]["current"] is True

    unchanged = client.put(
        "/api/v1/english/words/book",
        headers=headers,
        json={"bookId": "gaokao-3500"},
    )
    assert unchanged.json() == {"bookId": "gaokao-3500", "dailyNewWords": 12}

    rejected = client.put(
        "/api/v1/english/words/book",
        headers=headers,
        json={"bookId": "gaokao-3500", "dailyNewWords": -1},
    )
    assert rejected.status_code == 422
    assert fetch(UserProfile)[0].subject_scopes["english"]["dailyNewWords"] == 12


def queue(client, headers=None, **params):
    response = client.get("/api/v1/english/words/queue", headers=headers or auth_headers(), params=params)
    assert response.status_code == 200
    return response.json()


def seed_gaokao_words(total):
    return seed(*(Word(headword=f"word-{i:03}", level="gaokao-3500") for i in range(total)))


def test_queue_refills_legacy_batch_without_changing_review_schedule(client):
    headers = auth_headers()
    assert client.get("/api/v1/profile", headers=headers).status_code == 200
    word_ids = seed_gaokao_words(45)
    due = datetime.now(timezone.utc) - timedelta(hours=1)
    future = due + timedelta(days=1)
    schedule = {"reps": 2, "interval_days": 4}
    seed(*(
        VocabState(user_id=1, word_id=word_id, fsrs_state=schedule, due_at=due if i == 0 else future)
        for i, word_id in enumerate(word_ids[:20])
    ))

    result = queue(client, limit=5)
    assert result[0]["id"] == str(word_ids[0]) and not result[0]["isNew"]
    assert len(result) == 5
    assert all(item["isNew"] and int(item["id"]) in word_ids[20:] for item in result[1:])
    assert queue(client, limit=5) == result
    assert queue(client, cursor=str(word_ids[19]), limit=100) == result[1:]
    states = fetch(VocabState)
    assert len(states) == 24
    assert all(state.fsrs_state == schedule for state in states if state.word_id in word_ids[:20])
    assert {state.due_at.replace(tzinfo=timezone.utc) for state in states if state.word_id in word_ids[:20]} == {
        due, future
    }

    assert client.put(
        "/api/v1/english/words/book", headers=headers,
        json={"bookId": "gaokao-3500", "dailyNewWords": 0},
    ).status_code == 200
    assert queue(client, limit=100) == result
    assert len(fetch(VocabState)) == 24


def test_queue_daily_limit_survives_attempts_refresh_and_midnight(client, monkeypatch):
    headers = auth_headers()
    word_ids = seed_gaokao_words(12)
    assert client.put(
        "/api/v1/english/words/book",
        headers=headers,
        json={"bookId": "gaokao-3500", "dailyNewWords": 2},
    ).status_code == 200

    class Clock(datetime):
        current = datetime(2026, 1, 15, 15, 59, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz)

    monkeypatch.setattr(english, "datetime", Clock)
    assert queue(client, cursor="1", limit=100) == []
    first = queue(client, limit=1)
    assert len(first) == len(fetch(VocabState)) == 1
    assert queue(client, limit=1) == first
    full = queue(client, limit=100)
    assert len(full) == 2 and full[:1] == first
    for item in full:
        assert client.post(
            "/api/v1/english/words/attempt",
            headers=headers,
            json={"wordId": int(item["id"]), "correct": True},
        ).status_code == 200
    assert queue(client, limit=100) == []
    assert queue(client, limit=1) == []
    unseen_id = next(word_id for word_id in word_ids if all(str(word_id) != item["id"] for item in full))
    blocked = client.post(
        "/api/v1/english/words/attempt", headers=headers, json={"wordId": unseen_id, "correct": True}
    )
    assert blocked.status_code == 409
    assert len(fetch(VocabState)) == 2

    Clock.current += timedelta(minutes=2)
    next_day = queue(client, limit=100)
    assert len(next_day) == 2
    assert {item["id"] for item in next_day}.isdisjoint({item["id"] for item in full})
    assert len(fetch(VocabState)) == 4

    Clock.current += timedelta(days=1)
    assert queue(client, limit=100) == next_day
    for item in next_day:
        assert client.post(
            "/api/v1/english/words/attempt",
            headers=headers,
            json={"wordId": int(item["id"]), "correct": True},
        ).status_code == 200
    assert queue(client, limit=100) == []
    assert len(fetch(VocabState)) == 4


def test_queue_falls_back_for_legacy_book_and_isolates_users(client):
    first = auth_headers()
    second = auth_headers(uid="uid-second", username="second")
    assert client.get("/api/v1/profile", headers=first).status_code == 200
    assert client.get("/api/v1/profile", headers=second).status_code == 200
    gaokao_id, other_id = seed(
        Word(headword="challenge", level="gaokao-3500"), Word(headword="serendipity", level="cet4")
    )
    profile = client.put(
        "/api/v1/profile", headers=first,
        json={"subjectScopes": {"english": {"wordBook": "cet4", "dailyNewWords": 1}}},
    )
    assert profile.status_code == 200
    seed(VocabState(user_id=1, word_id=other_id, fsrs_state={"reps": 2}, due_at=None))
    books = client.get("/api/v1/english/words/books", headers=first).json()
    assert [(book["id"], book["current"]) for book in books] == [("gaokao-3500", True)]
    assert [(item["id"], item["isNew"]) for item in queue(client, first)] == [
        (str(other_id), False), (str(gaokao_id), True)
    ]
    assert [(item["id"], item["isNew"]) for item in queue(client, second)] == [(str(gaokao_id), True)]
    assert {(state.user_id, state.word_id) for state in fetch(VocabState)} == {
        (1, other_id), (1, gaokao_id), (2, gaokao_id)
    }


def test_parallel_queues_do_not_duplicate_new_states(client):
    headers = auth_headers()
    seed_gaokao_words(30)
    assert client.get("/api/v1/profile", headers=headers).status_code == 200
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda _: queue(client, headers), range(4)))
    assert all(result == results[0] for result in results)
    assert len(results[0]) == len(fetch(VocabState)) == 20


def test_writing_tasks_list_and_type_filter(client):
    seed(
        ContentItem(
            subject="english",
            kind="writing_prompt",
            stem={
                "title": "续写：丢失的项链",
                "introZh": "阅读下面材料，根据情节续写。",
                "material": "She opened the box and found it empty.",
                "type": "continuation",
                "framework": [
                    {"label": "人物", "answer": "Lily 与母亲"},
                    {"label": "冲突", "answer": "项链失窃"},
                ],
            },
            answer={},
        ),
        ContentItem(
            subject="english",
            kind="writing_prompt",
            stem={
                "title": "申请信：志愿者",
                "introZh": "写一封申请信。",
                "material": "You want to be a volunteer.",
                "type": "application",
                "framework": [{"label": "称呼", "answer": "Dear Sir or Madam,"}],
            },
            answer={},
        ),
        ContentItem(subject="english", kind="practice_vocab", stem={"text": "无关题"}, answer={}),
    )

    listing = client.get("/api/v1/english/writing/tasks", headers=auth_headers())
    assert listing.status_code == 200
    assert len(listing.json()) == 2

    continuation = client.get(
        "/api/v1/english/writing/tasks?type=continuation", headers=auth_headers()
    ).json()
    assert len(continuation) == 1
    task = continuation[0]
    assert task["type"] == "continuation"
    assert task["title"] == "续写：丢失的项链"
    assert task["introZh"].startswith("阅读下面材料")
    assert task["material"].startswith("She opened")
    assert task["framework"] == [
        {"label": "人物", "answer": "Lily 与母亲"},
        {"label": "冲突", "answer": "项链失窃"},
    ]

    application = client.get(
        "/api/v1/english/writing/tasks?type=application", headers=auth_headers()
    ).json()
    assert [item["title"] for item in application] == ["申请信：志愿者"]

    assert client.get(
        "/api/v1/english/writing/tasks?type=summary", headers=auth_headers()
    ).json() == []


def test_english_writing_works_list_and_detail(client):
    headers = auth_headers()
    assert client.get("/api/v1/profile", headers=headers).status_code == 200
    work_id, chinese_work_id = seed(
        WritingWork(user_id=1, subject="english", work_type="continuation", title="The Lost Necklace"),
        WritingWork(user_id=1, subject="chinese", work_type="composition", title="语文习作"),
    )
    seed(
        WritingVersion(work_id=work_id, version_no=1, text="Version one."),
        WritingVersion(work_id=work_id, version_no=2, text="Version two."),
    )

    listing = client.get("/api/v1/english/writing/works", headers=headers)
    assert listing.status_code == 200
    works = listing.json()
    assert [work["id"] for work in works] == [work_id]
    assert works[0]["subject"] == "english"
    assert [version["versionNo"] for version in works[0]["versions"]] == [1, 2]

    detail = client.get(f"/api/v1/english/writing/works/{work_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["versions"][1]["text"] == "Version two."

    chinese_work = client.get(
        f"/api/v1/english/writing/works/{chinese_work_id}", headers=headers
    )
    assert chinese_work.status_code == 404

    stranger = client.get(
        f"/api/v1/english/writing/works/{work_id}",
        headers=auth_headers(uid="uid-other", username="other"),
    )
    assert stranger.status_code == 404
    assert stranger.json()["error"]["code"] == "work_not_found"


def test_word_attempt_records_stage_duration_and_state(client):
    headers = auth_headers()
    word_id = seed(
        Word(headword="abandon", definitions=[{"pos": "v.", "meaning": "放弃"}], level="gaokao-3500")
    )[0]

    first = client.post(
        "/api/v1/english/words/attempt",
        headers=headers,
        json={"wordId": word_id, "correct": True, "stage": "recognize", "durationS": 4},
    )
    assert first.status_code == 200
    body = first.json()
    assert body["wordId"] == word_id
    assert body["state"] == "new"
    assert body["dueAt"]

    states = fetch(VocabState)
    assert len(states) == 1
    fsrs = states[0].fsrs_state
    assert fsrs["stage"] == "recognize"
    assert fsrs["duration_s"] == 4
    assert fsrs["reps"] == 1

    wrong = client.post(
        "/api/v1/english/words/attempt",
        headers=headers,
        json={"wordId": word_id, "correct": False, "stage": "spell", "durationS": 12},
    )
    assert wrong.status_code == 200
    assert wrong.json()["state"] == "learning"

    missing = client.post(
        "/api/v1/english/words/attempt", headers=headers, json={"wordId": 999999, "correct": True}
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "word_not_found"


def test_practice_submit_details_and_recommendations(client):
    headers = auth_headers()
    vocab_a, vocab_b, grammar_a, grammar_b = seed(
        ContentItem(
            subject="english",
            kind="practice_vocab",
            stem={"text": "abandon 的含义", "options": ["放弃", "细菌"]},
            answer={"index": 0},
            explanation={"text": "abandon 意为放弃"},
        ),
        ContentItem(
            subject="english",
            kind="practice_vocab",
            stem={"text": "curiosity 的含义", "options": ["好奇", "机缘"]},
            answer={"index": 0},
            explanation={"text": "curiosity 意为好奇"},
        ),
        ContentItem(
            subject="english",
            kind="practice_grammar",
            stem={"text": "He ______ (go) to school daily.", "given": True},
            answer={"text": "goes"},
            explanation={"text": "主语为第三人称单数"},
        ),
        ContentItem(
            subject="english",
            kind="practice_grammar",
            stem={"text": "Look! They ______ running.", "given": False},
            answer={"text": "are"},
            explanation={"text": "现在进行时"},
        ),
    )
    answers = {
        str(vocab_a): 0,
        str(vocab_b): 0,
        str(grammar_a): "goes",
        str(grammar_b): "are",
    }

    all_right = client.post(
        "/api/v1/english/practice/submit", headers=headers, json={"answers": answers}
    )
    assert all_right.status_code == 200
    body = all_right.json()
    assert body["score"] == 4
    assert body["total"] == 4
    assert body["recommendedNext"] is None
    assert all(detail["errorType"] is None for detail in body["details"])
    assert body["details"][0] == {
        "id": str(vocab_a),
        "correct": True,
        "expected": 0,
        "errorType": None,
    }

    half_wrong = dict(answers)
    half_wrong[str(vocab_a)] = 1
    half_wrong[str(vocab_b)] = 1
    response = client.post(
        "/api/v1/english/practice/submit", headers=headers, json={"answers": half_wrong}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["score"] == 2
    assert body["total"] == 4
    assert body["recommendedNext"] == "repractice"
    vocab_detail = next(detail for detail in body["details"] if detail["id"] == str(vocab_a))
    assert vocab_detail["correct"] is False
    assert vocab_detail["expected"] == 0
    assert vocab_detail["errorType"] is None

    vocab_only_wrong = dict(answers)
    vocab_only_wrong[str(vocab_b)] = 1
    response = client.post(
        "/api/v1/english/practice/submit", headers=headers, json={"answers": vocab_only_wrong}
    )
    body = response.json()
    assert body["score"] == 3
    assert body["recommendedNext"] == "words"

    grammar_only_wrong = dict(answers)
    grammar_only_wrong[str(grammar_a)] = "go"
    response = client.post(
        "/api/v1/english/practice/submit", headers=headers, json={"answers": grammar_only_wrong}
    )
    body = response.json()
    assert body["score"] == 3
    assert body["recommendedNext"] is None
