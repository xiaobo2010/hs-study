import asyncio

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
    updated = client.put(
        "/api/v1/english/words/book",
        headers=headers,
        json={"bookId": "cet4", "dailyNewWords": 20},
    )
    assert updated.status_code == 200
    assert updated.json() == {"bookId": "cet4", "dailyNewWords": 20}

    profiles = fetch(UserProfile)
    assert len(profiles) == 1
    assert profiles[0].subject_scopes == {"english": {"wordBook": "cet4", "dailyNewWords": 20}}

    books = client.get("/api/v1/english/words/books", headers=headers).json()
    assert books[0]["current"] is False

    switched = client.put(
        "/api/v1/english/words/book",
        headers=headers,
        json={"bookId": "gaokao-3500"},
    )
    assert switched.json() == {"bookId": "gaokao-3500", "dailyNewWords": 20}
    assert client.get("/api/v1/english/words/books", headers=headers).json()[0]["current"] is True

    profiles = fetch(UserProfile)
    assert len(profiles) == 1
    assert profiles[0].subject_scopes["english"]["wordBook"] == "gaokao-3500"
    assert profiles[0].subject_scopes["english"]["dailyNewWords"] == 20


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
