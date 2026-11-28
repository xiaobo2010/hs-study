import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.db.engine import SessionLocal
from app.models import ContentItem, ReviewTask
from app.services.dictation_catalog import (
    EXTENSION_VOLUME,
    FALLBACK_VOLUME,
    GENRE_COMPOSITE,
    GENRE_POETRY,
    GENRE_PROSE,
    PLACEMENT_BY_TITLE,
    TEXT_TYPE_GENRE_CLASS,
    DictationCategory,
    build_catalog,
    classify,
    load_catalog,
)
from tests.conftest import auth_headers


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


def _run(coro):
    return asyncio.run(coro)


def seed(*rows):
    async def run():
        async with SessionLocal() as db:
            db.add_all(rows)
            await db.commit()
            return [row.id for row in rows]

    return _run(run())


def context_item(stem: dict, answer: str = "测试答案", difficulty: int = 1, source_key: str | None = None) -> ContentItem:
    return ContentItem(
        subject="chinese",
        kind="context",
        stem=stem,
        answer={"text": answer},
        difficulty=difficulty,
        source_key=source_key,
    )


def test_textbook_placements_cover_53_pieces_with_19_extensions():
    catalog = load_catalog()
    assert len(catalog) == 72
    titles = {piece.title for piece in catalog}
    mapped = set(PLACEMENT_BY_TITLE)
    assert len(mapped) == 53
    assert mapped <= titles
    extensions = titles - mapped
    assert len(extensions) == 19
    assert {"《老子》八章", "《孟子》一则", "逍遥游"} <= extensions
    assert all(
        PLACEMENT_BY_TITLE[title].unit and (PLACEMENT_BY_TITLE[title].lesson or PLACEMENT_BY_TITLE[title].unit == "古诗词诵读")
        for title in mapped
    )


def test_genre_split_matches_course_catalog():
    catalog = load_catalog()
    classes = [TEXT_TYPE_GENRE_CLASS.get(piece.genre.strip()) for piece in catalog]
    assert all(cls is not None for cls in classes)
    assert classes.count(GENRE_PROSE) == 32
    assert classes.count(GENRE_POETRY) == 40


def test_classify_uses_textbook_placements_and_genre_metadata():
    assert classify({"title": "劝学", "genre": "论说文"}) == DictationCategory(
        piece="劝学", volume="必修上册", unit="第6单元", lesson="第10课", genre_class=GENRE_PROSE
    )
    assert classify({"title": "登高"}) == DictationCategory(
        piece="登高", volume="必修上册", unit="第3单元", lesson="第8课", genre_class=GENRE_POETRY
    )
    assert classify({"title": "琵琶行（并序）"}) == DictationCategory(
        piece="琵琶行（并序）", volume="必修上册", unit="第3单元", lesson="第8课", genre_class=GENRE_POETRY
    )
    assert classify({"title": "《论语》十二章"}) == DictationCategory(
        piece="《论语》十二章", volume="选择性必修上册", unit="第2单元", lesson="第5课", genre_class=GENRE_PROSE
    )
    assert classify({"title": "大学"}) == DictationCategory(
        piece="大学", volume="选择性必修上册", unit="第2单元", lesson="第5课", genre_class=GENRE_PROSE
    )
    assert classify({"title": "离骚"}) == DictationCategory(
        piece="离骚", volume="选择性必修下册", unit="第1单元", lesson="第1课", genre_class=GENRE_POETRY
    )
    assert classify({"title": "虞美人·春花秋月何时了"}) == DictationCategory(
        piece="虞美人·春花秋月何时了", volume="必修上册", unit="古诗词诵读", lesson="", genre_class=GENRE_POETRY
    )
    assert classify({"title": "《老子》八章"}) == DictationCategory(
        piece="《老子》八章", volume=EXTENSION_VOLUME, unit="", lesson="", genre_class=GENRE_PROSE
    )
    assert classify({"title": "登高", "module": "诗词曲"}) == DictationCategory(
        piece="登高", volume="必修上册", unit="第3单元", lesson="第8课", genre_class=GENRE_POETRY
    )
    assert classify({"title": "劝学", "genre": "奇体"}) == DictationCategory(
        piece="劝学", volume="必修上册", unit="第6单元", lesson="第10课", genre_class=GENRE_PROSE
    )
    assert classify({"title": "不存在的篇目", "genre": "论说文"}) == DictationCategory(
        piece="", volume=FALLBACK_VOLUME, unit="", lesson="", genre_class=GENRE_PROSE
    )
    assert classify({"title": "不存在的篇目"}) == DictationCategory(
        piece="", volume=FALLBACK_VOLUME, unit="", lesson="", genre_class=GENRE_COMPOSITE
    )
    assert classify({"title": "菩萨蛮"}) == DictationCategory(
        piece="", volume=FALLBACK_VOLUME, unit="", lesson="", genre_class=GENRE_COMPOSITE
    )
    assert classify({}) == DictationCategory(
        piece="", volume=FALLBACK_VOLUME, unit="", lesson="", genre_class=GENRE_COMPOSITE
    )


def test_build_catalog_orders_by_volume_lesson_with_recital_last():
    entries = build_catalog(
        [
            ("虞美人·春花秋月何时了", None, None),
            ("劝学", None, None),
            ("短歌行", None, None),
            ("《老子》八章", None, None),
            (None, None, None),
            ("登高", None, None),
            ("劝学", "必修", "论说文"),
        ]
    )
    assert [entry.piece for entry in entries] == [
        "短歌行",
        "登高",
        "劝学",
        "虞美人·春花秋月何时了",
        "《老子》八章",
        "",
    ]
    assert (entries[0].unit, entries[0].lesson) == ("第3单元", "第7课")
    assert (entries[3].unit, entries[3].lesson) == ("古诗词诵读", "")
    assert (entries[4].volume, entries[4].unit) == (EXTENSION_VOLUME, "")
    assert (entries[5].volume, entries[5].genre_class) == (FALLBACK_VOLUME, GENRE_COMPOSITE)


def test_dictation_catalog_lists_pieces_with_metadata(client):
    seed(
        context_item({"title": "劝学", "source": "《劝学》荀子", "hint": "情境一"}),
        context_item({"title": "劝学", "source": "《劝学》荀子", "hint": "情境二"}),
        context_item({"title": "将进酒", "source": "《将进酒》李白", "hint": "情境三"}),
        context_item({"hint": "无篇目情境"}),
        ContentItem(subject="chinese", kind="word_meaning", stem={"phenomenon": "通假"}, answer={"text": "同曝"}),
    )
    headers = auth_headers()

    response = client.get("/api/v1/chinese/dictation/catalog?kind=context", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert all(set(entry) == {"piece", "author", "volume", "module", "unit", "lesson", "genreClass"} for entry in body)
    assert body == [
        {
            "piece": "劝学",
            "author": "荀子",
            "volume": "必修上册",
            "module": "必修上册",
            "unit": "第6单元",
            "lesson": "第10课",
            "genreClass": GENRE_PROSE,
        },
        {
            "piece": "将进酒",
            "author": "李白",
            "volume": "选择性必修上册",
            "module": "选择性必修上册",
            "unit": "古诗词诵读",
            "lesson": "",
            "genreClass": GENRE_POETRY,
        },
        {
            "piece": "",
            "author": "",
            "volume": FALLBACK_VOLUME,
            "module": FALLBACK_VOLUME,
            "unit": "",
            "lesson": "",
            "genreClass": GENRE_COMPOSITE,
        },
    ]

    words = client.get("/api/v1/chinese/dictation/catalog?kind=word_meaning", headers=headers)
    assert words.json() == [
        {
            "piece": "",
            "author": "",
            "volume": FALLBACK_VOLUME,
            "module": FALLBACK_VOLUME,
            "unit": "",
            "lesson": "",
            "genreClass": GENRE_COMPOSITE,
        }
    ]

    rejected = client.get("/api/v1/chinese/dictation/catalog?kind=writing_reference", headers=headers)
    assert rejected.status_code == 422


def test_queue_filters_by_volume_genre_piece_before_pagination(client):
    composite_ids = seed(
        *[context_item({"hint": f"无篇目{i}"}, source_key=f"composite:{i}") for i in range(21)]
    )
    poetry_ids = seed(context_item({"title": "登高", "source": "《登高》杜甫", "hint": "无边落木"}))
    prose_ids = seed(
        context_item({"title": "劝学", "source": "《劝学》荀子", "hint": "积土成山"}),
        context_item({"title": "劝学", "source": "《劝学》荀子", "hint": "锲而不舍"}),
    )
    other_poetry_ids = seed(context_item({"title": "将进酒", "source": "《将进酒》李白", "hint": "君不见"}))
    headers = auth_headers()

    prose = client.get("/api/v1/chinese/dictation/queue?kind=context&genre=prose", headers=headers)
    assert [item["id"] for item in prose.json()] == [str(item_id) for item_id in prose_ids]

    dual = client.get("/api/v1/chinese/dictation/queue?kind=context&volume=必修上册&genre=poetry", headers=headers)
    assert [item["id"] for item in dual.json()] == [str(poetry_ids[0])]

    other_dual = client.get(
        "/api/v1/chinese/dictation/queue?kind=context&volume=选择性必修上册&genre=poetry", headers=headers
    )
    assert [item["id"] for item in other_dual.json()] == [str(other_poetry_ids[0])]

    limited = client.get("/api/v1/chinese/dictation/queue?kind=context&volume=必修上册&limit=1", headers=headers)
    assert [item["id"] for item in limited.json()] == [str(poetry_ids[0])]

    aliased = client.get("/api/v1/chinese/dictation/queue?kind=context&module=必修上册", headers=headers)
    assert [item["id"] for item in aliased.json()] == [str(poetry_ids[0]), *(str(i) for i in prose_ids)]
    assert all(item["module"] == item["volume"] == "必修上册" for item in aliased.json())

    by_piece = client.get("/api/v1/chinese/dictation/queue?kind=context&piece=劝学", headers=headers)
    assert [item["id"] for item in by_piece.json()] == [str(item_id) for item_id in prose_ids]
    assert all(
        item["piece"] == "劝学" and item["unit"] == "第6单元" and item["lesson"] == "第10课"
        for item in by_piece.json()
    )

    combined = client.get(
        "/api/v1/chinese/dictation/queue?kind=context&genre=poetry&piece=劝学", headers=headers
    )
    assert combined.json() == []

    collected = []
    cursor = ""
    for _ in range(3):
        page = client.get(
            f"/api/v1/chinese/dictation/queue?kind=context&genre=composite&limit=10&cursor={cursor}",
            headers=headers,
        ).json()
        collected.extend(page)
        if len(page) < 10:
            break
        cursor = page[-1]["id"]
    assert [item["id"] for item in collected] == [str(item_id) for item_id in composite_ids]

    rejected = client.get("/api/v1/chinese/dictation/queue?kind=context&genre=essay", headers=headers)
    assert rejected.status_code == 422


def test_queue_keeps_legacy_difficulty_query(client):
    ids = seed(
        context_item({"title": "劝学", "source": "《劝学》荀子", "hint": "情境一"}, difficulty=1),
        context_item({"title": "劝学", "source": "《劝学》荀子", "hint": "情境二"}, difficulty=2),
        context_item({"title": "劝学", "source": "《劝学》荀子", "hint": "情境三"}, difficulty=3),
    )
    headers = auth_headers()

    default = client.get("/api/v1/chinese/dictation/queue?kind=context", headers=headers)
    assert [item["difficulty"] for item in default.json()] == [1, 2, 3]
    assert all(
        item["volume"] == "必修上册" and item["genreClass"] == GENRE_PROSE for item in default.json()
    )

    filtered = client.get("/api/v1/chinese/dictation/queue?kind=context&difficulty=2", headers=headers)
    assert [item["id"] for item in filtered.json()] == [str(ids[1])]

    for bad in ("4", "0", "abc"):
        rejected = client.get(f"/api/v1/chinese/dictation/queue?kind=context&difficulty={bad}", headers=headers)
        assert rejected.status_code == 422, bad


def test_due_items_carry_category_metadata(client):
    ids = seed(context_item({"title": "登高", "source": "《登高》杜甫", "hint": "情境"}))
    headers = auth_headers()
    wrong = client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": ids[0], "text": "完全不对"},
    )
    assert wrong.status_code == 200

    async def expire():
        async with SessionLocal() as db:
            await db.execute(
                ReviewTask.__table__.update().values(due_at=datetime.now(timezone.utc) - timedelta(minutes=1))
            )
            await db.commit()

    _run(expire())
    due = client.get("/api/v1/chinese/dictation/due", headers=headers)
    assert due.status_code == 200
    body = due.json()
    assert len(body) == 1
    assert body[0]["piece"] == "登高"
    assert body[0]["volume"] == body[0]["module"] == "必修上册"
    assert body[0]["unit"] == "第3单元"
    assert body[0]["lesson"] == "第8课"
    assert body[0]["genreClass"] == GENRE_POETRY
