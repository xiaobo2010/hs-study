from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.db.engine import SessionLocal
from app.models.coach import CoachMessage, CoachSession
from app.models.library import LibraryResource
from app.models.memory import MemoryItem
from app.models.note import MathNote
from app.models.user import User
from app.models.writing import WritingMaterial, WritingVersion, WritingWork
from tests import _resource_app  # noqa: F401
from tests.conftest import auth_headers

API = "/api/v1/me/library"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-library-other", username="library-other")


def _run(coro):
    return asyncio.run(coro)


def _user_id(uid: str = "uid-student") -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()

    return _run(run())


def _seed_existing(user_id: int) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            work = WritingWork(
                user_id=user_id, subject="chinese", work_type="composition", title="旧作文"
            )
            db.add(work)
            await db.flush()
            db.add(
                WritingMaterial(
                    user_id=user_id, kind="note", title="旧素材", content="素材内容", verification="unverified"
                )
            )
            db.add(WritingVersion(work_id=work.id, version_no=1, text="作文内容"))
            db.add(
                MathNote(
                    user_id=user_id,
                    knowledge_code="MATH-1",
                    title="旧笔记",
                    content="笔记内容",
                )
            )
            db.add(MemoryItem(user_id=user_id, kind="personal", title="旧记忆", content="记忆内容"))
            session = CoachSession(user_id=user_id, title="旧会话")
            db.add(session)
            await db.flush()
            db.add(CoachMessage(session_id=session.id, user_id=user_id, role="user", content="对话内容"))
            await db.commit()

    _run(run())


def _resource_count(user_id: int) -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return int(
                await db.scalar(
                    select(func.count())
                    .select_from(LibraryResource)
                    .where(LibraryResource.user_id == user_id)
                )
                or 0
            )

    return _run(run())


def _plot_payload(**overrides) -> dict:
    payload = {
        "functions": ["x^2"],
        "xRange": [-5, 5],
        "yRange": [-2, 10],
        "svg": '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0L1 1"/></svg>',
    }
    payload.update(overrides)
    return payload


def _create_plot(client, title: str = "函数图", **overrides):
    return client.post(
        API,
        headers=STUDENT,
        json={"kind": "function_plot", "title": title, "payload": _plot_payload(**overrides)},
    )


def test_create_plot_list_detail_and_storage(client):
    created = _create_plot(client)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["kind"] == "function_plot"
    assert body["id"].startswith("function_plot:")
    assert body["deletable"] is True
    assert body["downloadable"] is True
    assert body["payload"]["functions"] == ["x^2"]

    listed = client.get(API, headers=STUDENT)
    assert listed.status_code == 200
    data = listed.json()
    assert [item["id"] for item in data["items"]] == [body["id"]]
    assert data["storage"]["library"]["count"] == 1
    assert data["storage"]["usedBytes"] == data["storage"]["library"]["bytes"]

    detail = client.get(f"{API}/{body['id']}", headers=STUDENT)
    assert detail.status_code == 200
    assert detail.json()["payload"]["xRange"] == [-5, 5]


def test_create_calculation_round_trip_and_rename(client):
    created = client.post(
        API,
        headers=STUDENT,
        json={
            "kind": "calculation",
            "title": "科学计算",
            "payload": {
                "expression": "sin(30)",
                "result": 0.5,
                "angleMode": "DEG",
                "history": [{"expression": "1+1", "result": 2, "angleMode": "deg"}],
            },
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["payload"]["angleMode"] == "deg"
    assert body["summary"] == "sin(30) = 0.5"

    renamed = client.patch(f"{API}/{body['id']}", headers=STUDENT, json={"title": "新标题"})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "新标题"


def test_svg_is_sanitized_and_executable_svg_rejected(client):
    unsafe = _create_plot(
        client,
        svg='<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
    )
    assert unsafe.status_code == 422
    assert unsafe.json()["error"]["code"] == "library_svg_unsafe"

    safe = _create_plot(
        client,
        svg='<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0L1 1" onclick="x"/></svg>',
    )
    assert safe.status_code == 201, safe.text
    assert "onclick" not in safe.json()["payload"]["svg"]


def test_list_filters_and_cursor_pagination(client):
    tokens = []
    for title in ("图一", "图二", "图三"):
        response = _create_plot(client, title=title)
        assert response.status_code == 201
        tokens.append(response.json()["id"])

    first = client.get(f"{API}?kind=function_plot&limit=2", headers=STUDENT)
    assert first.status_code == 200
    first_body = first.json()
    assert len(first_body["items"]) == 2
    assert first_body["nextCursor"]

    second = client.get(
        f"{API}?kind=function_plot&limit=2&cursor={first_body['nextCursor']}",
        headers=STUDENT,
    )
    assert second.status_code == 200
    second_body = second.json()
    assert len(second_body["items"]) == 1
    assert second_body["nextCursor"] is None
    assert {item["id"] for item in first_body["items"] + second_body["items"]} == set(tokens)

    query = client.get(f"{API}?q=图二", headers=STUDENT)
    assert query.status_code == 200
    assert [item["title"] for item in query.json()["items"]] == ["图二"]

    invalid = client.get(f"{API}?kind=unknown", headers=STUDENT)
    assert invalid.status_code == 422


def test_existing_personal_resources_aggregate_and_are_not_library_deletable(client):
    assert client.get(API, headers=STUDENT).status_code == 200
    user_id = _user_id()
    _seed_existing(user_id)

    listed = client.get(API, headers=STUDENT).json()
    kinds = {item["kind"] for item in listed["items"]}
    assert {"writing_material", "writing_work", "math_note", "memory", "coach_session"} <= kinds
    note_item = next(item for item in listed["items"] if item["kind"] == "math_note")
    memory_item = next(item for item in listed["items"] if item["kind"] == "memory")
    assert note_item["deletable"] is False
    assert memory_item["deletable"] is False
    assert any("记忆内容" in (item["summary"] or "") for item in listed["items"])
    assert listed["storage"]["texts"]["bytes"] >= len("笔记内容记忆内容".encode())

    detail = client.get(f"{API}/{memory_item['id']}", headers=STUDENT)
    assert detail.status_code == 200
    assert detail.json()["memory"]["content"] == "记忆内容"

    blocked = client.delete(f"{API}/{note_item['id']}", headers=STUDENT)
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "library_not_deletable"
    rename = client.patch(f"{API}/{note_item['id']}", headers=STUDENT, json={"title": "改"})
    assert rename.status_code == 422
    assert rename.json()["error"]["code"] == "library_not_renamable"


def test_delete_removes_new_resource_and_frees_storage(client):
    created = _create_plot(client).json()
    before = client.get(API, headers=STUDENT).json()["storage"]
    assert before["library"]["count"] == 1

    deleted = client.delete(f"{API}/{created['id']}", headers=STUDENT)
    assert deleted.status_code == 204
    after = client.get(API, headers=STUDENT).json()["storage"]
    assert after["library"] == {"count": 0, "bytes": 0}
    assert client.get(f"{API}/{created['id']}", headers=STUDENT).status_code == 404


def test_library_is_isolated_between_users(client):
    assert client.get(API, headers=OTHER).status_code == 200
    created = _create_plot(client).json()

    other_list = client.get(API, headers=OTHER).json()
    assert other_list["items"] == []
    assert client.get(f"{API}/{created['id']}", headers=OTHER).status_code == 404
    assert client.delete(f"{API}/{created['id']}", headers=OTHER).status_code == 404

    other_created = client.post(
        API,
        headers=OTHER,
        json={"kind": "calculation", "title": "别人的", "payload": {"expression": "1+1", "result": 2, "angleMode": "deg"}},
    )
    assert other_created.status_code == 201
    assert other_created.json()["id"] != created["id"]


def test_create_blocked_by_storage_quota(client, monkeypatch: pytest.MonkeyPatch):
    assert client.get(API, headers=STUDENT).status_code == 200
    user_id = _user_id()
    monkeypatch.setattr(settings, "storage_mb_free", 0)
    response = _create_plot(client)
    assert response.status_code == 413
    error = response.json()["error"]
    assert error["code"] == "storage_quota_exceeded"
    assert error["detail"] == {"usedBytes": 0, "limitBytes": 0}
    assert error["request_id"]
    assert _resource_count(user_id) == 0


def test_create_is_idempotent(client):
    headers = dict(STUDENT)
    headers["Idempotency-Key"] = "plot-idem-1"
    body = {"kind": "function_plot", "title": "幂等", "payload": _plot_payload()}
    first = client.post(API, headers=headers, json=body)
    second = client.post(API, headers=headers, json=body)
    assert first.status_code == 201
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]

    conflict = client.post(API, headers=headers, json={**body, "title": "不同"})
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"


def _seed_library_bytes(user_id: int, size: int) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            db.add(
                LibraryResource(
                    user_id=user_id,
                    kind="courseware",
                    title="已占空间",
                    summary="seed",
                    status="ready",
                    size_bytes=size,
                    source_type="html",
                    payload=None,
                )
            )
            await db.commit()

    _run(run())


def test_asset_upload_counts_library_space(client, monkeypatch: pytest.MonkeyPatch):
    assert client.get(API, headers=STUDENT).status_code == 200
    _seed_library_bytes(_user_id(), 12)
    monkeypatch.setattr(settings, "storage_mb_free", 0)
    response = client.post(
        "/api/v1/assets",
        headers=STUDENT,
        files={"file": ("x.png", b"\x89PNG\r\n\x1a\n payload", "image/png")},
    )
    assert response.status_code == 413
    error = response.json()["error"]
    assert error["code"] == "storage_quota_exceeded"
    assert error["detail"] == {"usedBytes": 12, "limitBytes": 0}


def test_writing_material_create_counts_library_space(client, monkeypatch: pytest.MonkeyPatch):
    assert client.get(API, headers=STUDENT).status_code == 200
    _seed_library_bytes(_user_id(), 12)
    monkeypatch.setattr(settings, "storage_mb_free", 0)
    response = client.post(
        "/api/v1/chinese/materials",
        headers=STUDENT,
        json={"kind": "note", "title": "素材", "content": "正文"},
    )
    assert response.status_code == 413
    error = response.json()["error"]
    assert error["code"] == "storage_quota_exceeded"
    assert error["detail"] == {"usedBytes": 12, "limitBytes": 0}


ASSET_BYTES = b"\x89PNG\r\n\x1a\n library download payload"


def _upload_asset(client, name: str = "page.png", content: bytes = ASSET_BYTES):
    return client.post(
        "/api/v1/assets",
        headers=STUDENT,
        files={"file": (name, content, "image/png")},
    )


def test_asset_download_uses_blob_and_detail_download_url(client):
    asset = _upload_asset(client)
    assert asset.status_code == 201, asset.text
    asset_id = asset.json()["id"]
    token = f"asset:{asset_id}"

    detail = client.get(f"{API}/{token}", headers=STUDENT)
    assert detail.status_code == 200
    assert detail.json()["downloadUrl"] == f"/api/v1/me/library/{token}/download"
    assert detail.json()["downloadable"] is True
    listed = client.get(f"{API}?kind=asset", headers=STUDENT).json()["items"][0]
    assert listed["downloadUrl"] == f"/api/v1/me/library/{token}/download"

    response = client.get(f"{API}/{token}/download", headers=STUDENT)
    assert response.status_code == 200
    assert response.content == ASSET_BYTES
    assert response.headers["content-type"].startswith("image/png")
    assert response.headers["x-content-type-options"] == "nosniff"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment;")
    assert 'filename="page.png"' in disposition

    assert client.get(f"{API}/{token}/download", headers=OTHER).status_code == 404


def test_function_plot_download_is_sanitized_svg_and_isolated(client):
    created = _create_plot(client, title="函数下载").json()
    detail = client.get(f"{API}/{created['id']}", headers=STUDENT)
    assert detail.status_code == 200
    assert detail.json()["downloadUrl"] == f"/api/v1/me/library/{created['id']}/download"

    response = client.get(f"{API}/{created['id']}/download", headers=STUDENT)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == "sandbox"
    assert response.content.startswith(b"<svg")
    assert b"<path" in response.content
    assert f"{created['id']}/download" in detail.json()["downloadUrl"]

    assert client.get(f"{API}/{created['id']}/download", headers=OTHER).status_code == 404


def test_calculation_download_and_unsafe_stored_svg_are_rejected(client):
    created = client.post(
        API,
        headers=STUDENT,
        json={
            "kind": "calculation",
            "title": "计算",
            "payload": {"expression": "1+1", "result": 2, "angleMode": "deg"},
        },
    ).json()
    response = client.get(f"{API}/{created['id']}/download", headers=STUDENT)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "library_download_unsupported"

    assert client.get(API, headers=STUDENT).status_code == 200
    user_id = _user_id()

    async def seed() -> int:
        async with SessionLocal() as db:
            row = LibraryResource(
                user_id=user_id,
                kind="function_plot",
                title="危险 SVG",
                summary="seed",
                status="ready",
                size_bytes=10,
                source_type="manual",
                payload={"svg": "<svg><script>alert(1)</script></svg>"},
            )
            db.add(row)
            await db.commit()
            return row.id

    row_id = _run(seed())
    response = client.get(f"{API}/function_plot:{row_id}/download", headers=STUDENT)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "library_download_unavailable"


def test_plot_state_round_trip_hidden_function_and_custom_color(client):
    state = {
        "functions": [
            {"expression": "x", "color": "#12ABef", "visible": True},
            {"expression": "x^2", "color": None, "visible": False},
        ],
        "xRange": [-5, 5],
        "yRange": [-2, 10],
    }
    created = _create_plot(
        client,
        title="带状态函数图",
        functions=["x", "x^2"],
        state=state,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["payload"]["functions"] == ["x", "x^2"]
    assert body["payload"]["state"] == state
    assert body["payload"]["state"]["functions"][1]["visible"] is False
    assert body["payload"]["state"]["functions"][0]["color"] == "#12ABef"

    detail = client.get(f"{API}/{body['id']}", headers=STUDENT)
    assert detail.status_code == 200
    assert detail.json()["payload"]["state"] == state
    assert detail.json()["payload"]["svg"]


def test_plot_state_must_match_legacy_fields(client):
    invalid_states = [
        {
            "functions": [{"expression": "x^2", "visible": True}, {"expression": "x", "visible": True}],
            "xRange": [-5, 5],
            "yRange": [-2, 10],
        },
        {
            "functions": [{"expression": "x", "visible": True}],
            "xRange": [-5, 5],
            "yRange": [-2, 10],
        },
        {
            "functions": [
                {"expression": "x", "visible": True},
                {"expression": "x^2", "visible": True},
            ],
            "xRange": [-4, 4],
            "yRange": [-2, 10],
        },
    ]
    for index, state in enumerate(invalid_states):
        response = _create_plot(
            client, title=f"不一致 {index}", functions=["x", "x^2"], state=state
        )
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "library_payload_invalid"

    extra = _create_plot(
        client,
        title="未知状态字段",
        functions=["x", "x^2"],
        state={
            "functions": [
                {"expression": "x", "visible": True, "extra": 1},
                {"expression": "x^2", "visible": False},
            ],
            "xRange": [-5, 5],
            "yRange": [-2, 10],
        },
    )
    assert extra.status_code == 422

    bad_color = _create_plot(
        client,
        title="坏颜色",
        functions=["x", "x^2"],
        state={
            "functions": [
                {"expression": "x", "color": "red", "visible": True},
                {"expression": "x^2", "visible": False},
            ],
            "xRange": [-5, 5],
            "yRange": [-2, 10],
        },
    )
    assert bad_color.status_code == 422
