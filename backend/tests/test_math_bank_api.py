"""Difficulty contract on the bank wire: status/source visible, answers still hidden."""

import asyncio

from app.db.engine import SessionLocal
from app.models import ContentItem
from tests.conftest import auth_headers

BANK = "/api/v1/math/bank"
QUESTIONS = f"{BANK}/questions"
YEAR = 2030
PAPER = "fixture"
REVISION = "20261123"
COMMIT = "eb6a0f156948155093f0cc2e5344e03bbb764856"
OPTIONS = [{"key": key, "text": f"选项 {key}"} for key in "ABCD"]
ESTIMATE_SOURCE = "依据题干步骤与选项结构推断"


def _item(number, *, difficulty=2, status="provided", source=None, answer="B", verified=False):
    stem = {
        "question_format": "single_choice",
        "title": f"合成 fixture 第 {number} 题",
        "text": f"合成题面 {number}",
        "options": OPTIONS,
        "blank_count": 0,
        "subquestion_count": 0,
        "figures": [],
        "source": {
            "year": YEAR,
            "paper": PAPER,
            "number": number,
            "section": "single",
            "revision": REVISION,
            "repo_commit": COMMIT,
            "license": "CC BY-SA 4.0",
        },
        "scoring": {"max_score": 5, "rule_known": True, "strategy": "all_or_nothing"},
        "needs_review": False,
        "warnings": [],
    }
    if status is not None:
        stem["difficulty_status"] = status
    if source is not None:
        stem["difficulty_source"] = source
    return ContentItem(
        subject="math",
        kind="exercise",
        source_type="bank",
        created_by=None,
        source_key=f"gaokao-math:{YEAR}:{PAPER}:q{number:02d}",
        difficulty=difficulty,
        verification_status="verified" if verified else "pending",
        stem=stem,
        answer={"kind": "single", "value": answer},
        explanation={"text": "参考解析：合成 fixture。"},
        knowledge_point_ids=[],
    )


def _seed(*items):
    async def run():
        async with SessionLocal() as db:
            for item in items:
                db.add(item)
            await db.flush()
            ids = [item.id for item in items]
            await db.commit()
            return ids

    return asyncio.run(run())


def _list(client, **params):
    response = client.get(QUESTIONS, headers=auth_headers(), params={"paper": PAPER, **params})
    assert response.status_code == 200, response.text
    return response.json()["items"]


def _detail(client, number):
    response = client.get(f"{QUESTIONS}/gaokao-math:{YEAR}:{PAPER}:q{number:02d}", headers=auth_headers())
    assert response.status_code == 200, response.text
    return response.json()


def test_list_and_detail_expose_estimated_status_and_source_without_answer(client):
    _seed(_item(1, status="estimated", source=ESTIMATE_SOURCE, difficulty=2))

    item = _list(client)[0]
    assert item["difficulty"] == 2
    assert item["difficultyStatus"] == "estimated"
    assert item["difficultySource"] == ESTIMATE_SOURCE
    assert "answer" not in item and "explanation" not in item

    detail = _detail(client, 1)
    assert detail["difficulty"] == 2
    assert detail["difficultyStatus"] == "estimated"
    assert detail["difficultySource"] == ESTIMATE_SOURCE
    assert detail["stem"]["difficultyStatus"] == "estimated"
    assert detail["stem"]["difficultySource"] == ESTIMATE_SOURCE
    assert "answer" not in detail and "explanation" not in detail
    assert detail["verificationStatus"] == "pending"
    assert detail["hasExplanation"] is True


def test_estimated_level_is_filterable_and_unmapped_stays_hidden(client):
    _seed(
        _item(1, status="estimated", source=ESTIMATE_SOURCE, difficulty=2),
        _item(2, status="unmapped", difficulty=2),
    )

    numbers = {item["number"] for item in _list(client, difficulty=2)}
    assert numbers == {1}

    by_number = {item["number"]: item for item in _list(client)}
    assert by_number[2]["difficulty"] is None
    assert by_number[2]["difficultyStatus"] == "unmapped"
    assert by_number[2]["difficultySource"] is None


def test_provided_difficulty_default_is_backward_compatible(client):
    _seed(_item(1, status="provided", difficulty=3, verified=True))

    item = _list(client)[0]
    assert item["difficulty"] == 3
    assert item["difficultyStatus"] == "provided"
    assert item["difficultySource"] is None

    detail = _detail(client, 1)
    assert detail["difficultyStatus"] == "provided"
    assert detail["stem"]["difficultyStatus"] == "provided"
    assert detail["stem"]["difficultySource"] is None


def test_missing_or_invalid_status_never_exposes_db_difficulty_placeholder(client):
    _seed(
        _item(1, status=None, difficulty=2),
        _item(2, status="guess", difficulty=3),
    )

    by_number = {item["number"]: item for item in _list(client)}
    for number, db_level in ((1, 2), (2, 3)):
        item = by_number[number]
        assert item["difficulty"] is None
        assert item["difficultyStatus"] == "unmapped"
        assert item["difficultySource"] is None
        detail = _detail(client, number)
        assert detail["difficulty"] is None
        assert detail["difficultyStatus"] == "unmapped"
        assert detail["stem"]["difficultyStatus"] == "unmapped"
    assert _list(client, difficulty=2) == []
    assert _list(client, difficulty=3) == []
