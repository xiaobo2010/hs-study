from __future__ import annotations

import asyncio
import json

from app.db.engine import SessionLocal
from app.models import ContentItem
from app.services import wenshu as wenshu_service
from tests.conftest import auth_headers

API = "/api/v1/chinese/wenshu"
HEADERS = auth_headers()
OTHER = auth_headers(uid="uid-wenshu-other", username="wenshu-other")


def _run(coro):
    return asyncio.run(coro)


def seed(*items: ContentItem) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            db.add_all(items)
            await db.commit()

    _run(run())


def content(
    collection: str,
    payload,
    *,
    key: str,
    kind: str = "writing_reference",
    extra: dict | None = None,
) -> ContentItem:
    stem = {"collection": collection, "payload": payload}
    if extra:
        stem.update(extra)
    return ContentItem(
        subject="chinese",
        kind=kind,
        stem=stem,
        source_key=f"wenshu:{collection}:{key}",
    )


def _me_payload(version: int | None = 0) -> dict:
    payload = {
        "fav": ["m01"],
        "myCards": [
            {
                "id": "mc1",
                "type": "person",
                "title": "我的素材",
                "themes": ["美与审美"],
                "text": "素材正文",
                "mine": True,
            }
        ],
        "myEssays": [
            {
                "id": "me1",
                "title": "我的作文",
                "qid": "q01",
                "themes": [],
                "words": 10,
                "paras": ["第一段"],
            }
        ],
        "myPassages": [
            {
                "id": "mp1",
                "text": "我的片段",
                "themes": [],
                "skill": [],
                "frame": "",
                "hint": "",
                "source": "",
                "at": 1,
            }
        ],
        "notes": {"e01": "笔记"},
        "drafts": {
            "rewrite": "改写",
            "parse": "解析",
            "practiceClaims": {"人与": "主张"},
            "practiceBlocks": {},
            "questionDrafts": {"q01": "草稿"},
            "langupDrafts": {},
            "passNotes": {},
        },
        "practice": {
            "mother": "人与",
            "questionId": "q01",
            "claim": "主张",
            "cardId": "m01",
        },
        "questionDrafts": {"q01": "题目草稿"},
        "langup": {
            "idx": 2,
            "draft": {},
            "seen": ["d01"],
            "hist": {},
            "marks": {},
            "star": [],
            "tab": "drill",
        },
        "read": ["m01"],
        "questionEdits": {"q01": {"id": "q01", "edited": True}},
    }
    if version is not None:
        payload["version"] = version
    return payload


def _payload_size(payload: dict) -> int:
    data = {key: value for key, value in payload.items() if key != "version"}
    return len(json.dumps(data, ensure_ascii=False).encode("utf-8"))


def test_library_empty_contract(client):
    response = client.get(f"{API}/library", headers=HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["essays"] == []
    assert body["passages"] == []
    assert body["cards"] == []
    assert body["questions"] == []
    assert body["frames"] == []
    assert body["mothers"] == []
    assert body["lexicon"] == []
    assert body["lexcats"] == []
    assert body["drills"] == []
    assert body["quotes"] == []
    assert body["cognition"] == {}
    assert body["units"] == []
    assert body["material"] == ""
    assert isinstance(body["revision"], str)
    assert body["revision"]


def test_library_maps_collections_without_losing_fields(client):
    card = {
        "id": "m01",
        "type": "person",
        "title": "伦勃朗",
        "themes": ["美与审美"],
        "text": "夜巡",
        "custom": "kept",
    }
    question = {
        "id": "q01",
        "qid": "2024-北京-1",
        "year": "2024",
        "region": "北京",
        "type": "材料作文",
        "material": "材料正文",
        "keywords": ["观察"],
        "angles": ["青年"],
        "tips": "",
        "mother": "人与",
    }
    langup = {
        "id": "d01",
        "plain": "原句",
        "cards": ["m01"],
        "demo": "示范",
        "why": "理由",
        "miss": "常见问题",
    }
    daily = {"k": "2024-01-01", "t": "句子", "a": "作者", "s": "出处", "n": "注释"}
    essay = {
        "id": "e01",
        "title": "范文",
        "themes": [],
        "exam": "2024",
        "qid": "q01",
        "words": 800,
        "paras": ["第一段"],
    }
    cognition = {
        "intro": "导语",
        "score_model": [],
        "dimensions": [],
        "material_craft": [],
        "deductions": [],
        "upgrade_path": [],
    }
    frame = {"id": "f01", "cat": "结构", "name": "对照式", "template": "", "example": "", "use": ""}
    mother = {"id": "人与", "name": "人与", "short": "人", "desc": "描述"}
    lexicon = {"w": "浸润", "cat": "动词", "gloss": "解释", "bad": "", "good": "", "note": ""}
    seed(
        content("materials", card, key="m01", kind="material"),
        content(
            "questions",
            question,
            key="q01",
            kind="writing_prompt",
            extra={
                "title": "作文题",
                "material": "材料正文",
                "requirements": ["要求一"],
                "angleHints": ["青年"],
                "angle_hints": ["青年"],
            },
        ),
        content("langup", langup, key="d01"),
        content("daily", daily, key="2024-01-01"),
        content("essays", essay, key="e01"),
        content("cognition", cognition, key="main"),
        content("frames", frame, key="f01"),
        content("mothers", mother, key="mother-1"),
        content("lexicon", lexicon, key="l01"),
        content("units", "第一单元", key="u01"),
        content("lexcats", "动词", key="c01"),
        content("material", "当前题面", key="current"),
        ContentItem(
            subject="chinese",
            kind="dictation",
            stem={"source": "课内"},
            source_key="bank:dictation:1",
        ),
    )
    body = client.get(f"{API}/library", headers=HEADERS).json()
    assert body["cards"] == [card]
    assert body["questions"] == [question]
    assert body["questions"][0]["qid"] == question["qid"]
    assert body["drills"] == [langup]
    assert body["drills"][0]["cards"] == ["m01"]
    assert body["quotes"] == [daily]
    assert body["essays"] == [essay]
    assert body["essays"][0]["qid"] == "q01"
    assert body["frames"] == [frame]
    assert body["mothers"] == [mother]
    assert body["lexicon"] == [lexicon]
    assert body["units"] == ["第一单元"]
    assert body["lexcats"] == ["动词"]
    assert body["cognition"] == cognition
    assert body["material"] == "当前题面"

    topics = client.get("/api/v1/chinese/composition/topics", headers=HEADERS).json()
    assert topics[0]["material"] == "材料正文"
    assert topics[0]["angleHints"] == ["青年"]


def test_library_revision_tracks_content(client):
    first = client.get(f"{API}/library", headers=HEADERS).json()["revision"]
    seed(content("frames", {"id": "f01", "name": "对照式"}, key="f01"))
    second = client.get(f"{API}/library", headers=HEADERS).json()["revision"]
    assert second != first
    assert client.get(f"{API}/library", headers=HEADERS).json()["revision"] == second


def test_cards_search_filter_and_pagination(client):
    seed(
        content(
            "materials",
            {
                "id": "m01",
                "type": "person",
                "title": "伦勃朗",
                "themes": ["美与审美"],
                "text": "夜巡与自画像",
            },
            key="m01",
            kind="material",
        ),
        content(
            "materials",
            {
                "id": "t01",
                "type": "theory",
                "title": "前理解",
                "themes": ["观察与猜想"],
                "text": "海德格尔",
            },
            key="t01",
            kind="material",
        ),
        content(
            "materials",
            {
                "id": "m02",
                "type": "person",
                "title": "孟德尔",
                "themes": ["观察与猜想"],
                "text": "豌豆实验",
            },
            key="m02",
            kind="material",
        ),
    )
    hit = client.get(f"{API}/cards", params={"q": "豌豆"}, headers=HEADERS).json()
    assert [card["id"] for card in hit["items"]] == ["m02"]
    typed = client.get(f"{API}/cards", params={"type": "theory"}, headers=HEADERS).json()
    assert [card["id"] for card in typed["items"]] == ["t01"]
    themed = client.get(
        f"{API}/cards", params={"theme": "观察与猜想"}, headers=HEADERS
    ).json()
    assert [card["id"] for card in themed["items"]] == ["t01", "m02"]

    first = client.get(f"{API}/cards", params={"limit": 2}, headers=HEADERS).json()
    assert [card["id"] for card in first["items"]] == ["m01", "t01"]
    assert first["nextCursor"]
    second = client.get(
        f"{API}/cards",
        params={"limit": 2, "cursor": first["nextCursor"]},
        headers=HEADERS,
    ).json()
    assert [card["id"] for card in second["items"]] == ["m02"]
    assert second["nextCursor"] is None

    empty = client.get(f"{API}/cards", headers=HEADERS).json()
    assert empty["items"]
    invalid = client.get(f"{API}/cards", params={"cursor": "bad"}, headers=HEADERS)
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_cursor"


def test_cards_empty_library(client):
    body = client.get(f"{API}/cards", headers=HEADERS).json()
    assert body == {"items": [], "nextCursor": None}


def test_me_empty_defaults(client):
    body = client.get(f"{API}/me", headers=HEADERS).json()
    assert body == {
        "fav": [],
        "myCards": [],
        "myEssays": [],
        "myPassages": [],
        "notes": {},
        "drafts": {},
        "practice": {},
        "questionDrafts": {},
        "langup": {},
        "read": [],
        "version": 0,
    }


def test_me_put_roundtrip_preserves_unknown_fields(client):
    payload = _me_payload(0)
    response = client.put(f"{API}/me", json=payload, headers=HEADERS)
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == 1
    for key in (
        "fav",
        "myCards",
        "myEssays",
        "myPassages",
        "notes",
        "drafts",
        "practice",
        "questionDrafts",
        "langup",
        "read",
    ):
        assert body[key] == payload[key]
    assert body["questionEdits"] == payload["questionEdits"]
    assert client.get(f"{API}/me", headers=HEADERS).json() == body


def test_me_version_conflict_and_if_match(client):
    first = client.put(f"{API}/me", json=_me_payload(0), headers=HEADERS)
    assert first.status_code == 200
    assert first.json()["version"] == 1

    stale = _me_payload(0)
    stale["fav"] = ["other"]
    conflict = client.put(f"{API}/me", json=stale, headers=HEADERS)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["detail"]["currentVersion"] == 1
    assert client.get(f"{API}/me", headers=HEADERS).json()["fav"] == ["m01"]

    without_version = _me_payload(None)
    advanced = client.put(
        f"{API}/me", json=without_version, headers={**HEADERS, "If-Match": '"1"'}
    )
    assert advanced.status_code == 200
    assert advanced.json()["version"] == 2

    mismatch = client.put(
        f"{API}/me", json=_me_payload(3), headers={**HEADERS, "If-Match": '"2"'}
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "wenshu_version_mismatch"

    stale_header = client.put(
        f"{API}/me", json=_me_payload(5), headers={**HEADERS, "If-Match": '"5"'}
    )
    assert stale_header.status_code == 409
    assert stale_header.json()["error"]["detail"]["currentVersion"] == 2

    wildcard = client.put(
        f"{API}/me", json=_me_payload(None), headers={**HEADERS, "If-Match": "*"}
    )
    assert wildcard.status_code == 200
    assert wildcard.json()["version"] == 3


def test_me_requires_version_or_if_match(client):
    response = client.put(f"{API}/me", json=_me_payload(None), headers=HEADERS)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "wenshu_version_required"

    invalid = client.put(
        f"{API}/me", json=_me_payload(0), headers={**HEADERS, "If-Match": "abc"}
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "wenshu_payload_invalid"


def test_me_owner_isolation(client):
    mine = client.put(f"{API}/me", json=_me_payload(0), headers=HEADERS)
    assert mine.status_code == 200

    other_empty = client.get(f"{API}/me", headers=OTHER).json()
    assert other_empty["version"] == 0
    assert other_empty["notes"] == {}

    other_payload = _me_payload(0)
    other_payload["notes"] = {"x": "other"}
    other_payload.pop("questionEdits")
    saved = client.put(f"{API}/me", json=other_payload, headers=OTHER)
    assert saved.status_code == 200
    assert saved.json()["version"] == 1

    kept = client.get(f"{API}/me", headers=HEADERS).json()
    assert kept["notes"] == {"e01": "笔记"}
    assert kept["version"] == 1


def test_me_payload_size_limit(client, monkeypatch):
    assert wenshu_service.MAX_ME_BYTES == 2 * 1024 * 1024
    payload = _me_payload(0)
    monkeypatch.setattr(wenshu_service, "MAX_ME_BYTES", _payload_size(payload) + 10)
    payload["notes"]["big"] = "记" * 100
    response = client.put(f"{API}/me", json=payload, headers=HEADERS)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "wenshu_payload_too_large"


def test_me_storage_quota(client, monkeypatch):
    payload = _me_payload(0)
    size = _payload_size(payload)
    monkeypatch.setattr(
        wenshu_service.storage_quota,
        "storage_limit_bytes",
        lambda plan: size - 1,
    )
    response = client.put(f"{API}/me", json=payload, headers=HEADERS)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "storage_quota_exceeded"


def test_me_size_counted_in_storage_usage(client):
    payload = _me_payload(0)
    size = _payload_size(payload)
    saved = client.put(f"{API}/me", json=payload, headers=HEADERS)
    assert saved.status_code == 200

    storage = client.get("/api/v1/me/storage", headers=HEADERS).json()
    assert storage["library"]["bytes"] == size
    assert storage["usedBytes"] == size


def test_me_update_is_not_double_counted(client, monkeypatch):
    payload = _me_payload(0)
    size = _payload_size(payload)
    monkeypatch.setattr(
        wenshu_service.storage_quota,
        "storage_limit_bytes",
        lambda plan: size + 10,
    )
    first = client.put(f"{API}/me", json=payload, headers=HEADERS)
    assert first.status_code == 200
    payload["version"] = 1
    second = client.put(f"{API}/me", json=payload, headers=HEADERS)
    assert second.status_code == 200
    assert second.json()["version"] == 2


def test_me_rejects_invalid_types(client):
    payload = _me_payload(0)
    payload["notes"] = ["bad"]
    assert client.put(f"{API}/me", json=payload, headers=HEADERS).status_code == 422

    payload = _me_payload(0)
    payload["version"] = -1
    assert client.put(f"{API}/me", json=payload, headers=HEADERS).status_code == 422

    payload = _me_payload(0)
    payload["version"] = "1"
    assert client.put(f"{API}/me", json=payload, headers=HEADERS).status_code == 422
