"""API auth contract for English/Math public entry points.

The production ingress must never answer an API request with an HTML login
page.  When identity is missing the backend contract is a JSON 401 body, so a
misconfigured proxy is obvious instead of surfacing as JavaScript
``TypeError: Failed to fetch`` in the browser.
"""

import pytest

from tests.conftest import auth_headers

PUBLIC_API_PATHS = (
    "/api/v1/english/words/queue",
    "/api/v1/english/practice/sets",
    "/api/v1/math/daily",
    "/api/v1/math/mistakes",
    "/api/v1/math/bank/papers",
)

SUBMIT_API_CALLS = (
    ("/api/v1/english/words/attempt", {"wordId": 1, "correct": True}),
    ("/api/v1/english/practice/submit", {"answers": {"1": 0}}),
    ("/api/v1/english/practice/generate", {"type": "grammar_cloze"}),
    ("/api/v1/english/writing/submit", {"taskType": "continuation", "text": "test"}),
    ("/api/v1/math/daily/attempt", {"date": "2026-11-27", "problemId": 1, "answer": "1"}),
    ("/api/v1/math/bank/attempts", {"source_key": "gaokao-math:x", "answer": {"kind": "single", "value": "A"}}),
)


@pytest.mark.parametrize("path", PUBLIC_API_PATHS)
def test_api_without_identity_returns_json_401(client, path):
    response = client.get(path)
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers.get("location") is None
    body = response.json()
    assert body["error"]["code"] == "missing_identity"
    assert body["error"]["message"]
    assert body["error"]["request_id"]


@pytest.mark.parametrize("path", PUBLIC_API_PATHS)
def test_api_with_identity_returns_json_200(client, path):
    response = client.get(path, headers=auth_headers())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    response.json()


@pytest.mark.parametrize(("path", "payload"), SUBMIT_API_CALLS)
def test_submit_api_without_identity_returns_json_401(client, path, payload):
    response = client.post(path, json=payload)
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers.get("location") is None
    body = response.json()
    assert body["error"]["code"] == "missing_identity"
    assert body["error"]["request_id"]


def test_english_and_math_reads_are_scoped_to_the_calling_user(client):
    # English: a vocabulary state created by user A must not appear in user B's queue.
    from app.db.engine import SessionLocal
    from app.models import User, VocabState, Word
    import asyncio

    async def seed():
        async with SessionLocal() as db:
            word = Word(headword="isolation", level="cet4")
            db.add(word)
            await db.flush()
            user_a = User(authentik_uid="uid-a", username="a", role="student")
            user_b = User(authentik_uid="uid-b", username="b", role="student")
            db.add_all([user_a, user_b])
            await db.flush()
            db.add(VocabState(user_id=user_a.id, word_id=word.id, fsrs_state={"reps": 2}, lapses=0))
            await db.commit()
            return word.id, user_a.id, user_b.id

    asyncio.run(seed())
    headers_a = auth_headers(uid="uid-a", username="a")
    headers_b = auth_headers(uid="uid-b", username="b")
    queue_a = client.get("/api/v1/english/words/queue", headers=headers_a, params={"limit": 10}).json()
    queue_b = client.get("/api/v1/english/words/queue", headers=headers_b, params={"limit": 10}).json()
    assert [item["word"] for item in queue_a] == ["isolation"]
    assert "isolation" not in [item["word"] for item in queue_b]

    # Math: bank attempts are private; another account gets 404.
    from app.models import Attempt, ContentItem

    async def seed_math():
        async with SessionLocal() as db:
            item = ContentItem(
                subject="math",
                kind="exercise",
                source_type="bank",
                created_by=None,
                source_key="gaokao-math:2030:fixture:q01",
                difficulty=2,
                verification_status="pending",
                stem={
                    "question_format": "single_choice",
                    "title": "隔离测试题",
                    "text": "题面",
                    "options": [
                        {"key": "A", "text": "1"},
                        {"key": "B", "text": "2"},
                        {"key": "C", "text": "3"},
                        {"key": "D", "text": "4"},
                    ],
                    "figures": [],
                    "source": {"year": 2030, "paper": "fixture", "number": 1},
                    "scoring": {"max_score": 5, "rule_known": True, "strategy": "all_or_nothing"},
                },
                answer={"kind": "single", "value": "B"},
                explanation={"text": "解析"},
            )
            db.add(item)
            await db.commit()
            return item.id

    item_id = asyncio.run(seed_math())
    accepted = client.post(
        "/api/v1/math/bank/attempts",
        headers=headers_a,
        json={"source_key": "gaokao-math:2030:fixture:q01", "answer": {"kind": "single", "value": "B"}},
    )
    assert accepted.status_code == 200
    attempt_id = accepted.json()["attemptId"]
    assert client.get(f"/api/v1/math/bank/attempts/{attempt_id}", headers=headers_a).status_code == 200
    assert client.get(f"/api/v1/math/bank/attempts/{attempt_id}", headers=headers_b).status_code == 404

    # The created attempt points at the seeded public row, not another user's content.
    async def read_attempt():
        async with SessionLocal() as db:
            attempt = await db.get(Attempt, attempt_id)
            assert attempt is not None
            assert attempt.content_item_id == item_id
            assert attempt.correct is True

    asyncio.run(read_attempt())
