import asyncio
import json

import pytest
from sqlalchemy import delete

from app.ai import ocr, providers
from app.ai.config import ai_settings
from app.ai.gateway import Principal
from app.ai.providers import UpstreamError
from app.db.engine import SessionLocal
from app.models.ai import AiModel
from app.services import math_solution
from app.workers import WorkerError, chinese
from tests._ai_db import make_session, prepare, run
from tests.conftest import auth_headers

STUDENT = auth_headers()
OWNER = auth_headers(uid="uid-owner", username="owner", groups="study-users,admins")
API = "/api/v1/courseware"


def _add_model(db, name, enabled=True, capabilities=None, min_plan=None):
    db.add(
        AiModel(
            name=name,
            rate=1,
            enabled=enabled,
            capabilities=list(capabilities or []),
            min_plan=min_plan,
        )
    )


async def _seed_models(rows):
    async with SessionLocal() as db:
        for row in rows:
            _add_model(db, **row)
        await db.commit()


def seed_models(*rows):
    asyncio.run(_seed_models(rows))


async def _clear_models():
    async with SessionLocal() as db:
        await db.execute(delete(AiModel))
        await db.commit()


def clear_models():
    asyncio.run(_clear_models())


async def _fake_upstream_configured():
    return True


def test_chinese_request_uses_enabled_resolved_default(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "disabled-default", enabled=False, capabilities=["text"])
            _add_model(db, "enabled-chat", capabilities=["text"])
            await db.commit()
            monkeypatch.setattr(ai_settings(), "default_model", "disabled-default")
            captured = []

            async def completion(payload, invocation=None):
                captured.append(payload)
                return {"choices": [{"message": {"content": "{}"}}], "usage": {}}

            async def reference(*args, **kwargs):
                return ""

            monkeypatch.setattr(chinese.providers, "chat_completion", completion)
            monkeypatch.setattr(chinese, "reference_context", reference)
            call = await chinese._request(
                db,
                Principal(user_id=1, role="student", plan="free"),
                endpoint="english.writing_review",
                system_prompt="system",
                user_text="user",
            )
            assert call["model"] == "enabled-chat"
            assert captured[0]["model"] == "enabled-chat"
        await engine.dispose()

    run(scenario())


def test_chinese_request_fails_before_upstream_without_eligible_model(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "premium-chat", capabilities=["text"], min_plan="premium")
            await db.commit()

            async def completion(payload, invocation=None):
                raise AssertionError("upstream must not be called")

            monkeypatch.setattr(chinese.providers, "chat_completion", completion)
            with pytest.raises(WorkerError) as excinfo:
                await chinese._request(
                    db,
                    Principal(user_id=1, role="student", plan="free"),
                    endpoint="chinese.outline",
                    system_prompt="system",
                    user_text="user",
                )
            assert excinfo.value.code == "AI_MODEL_UNAVAILABLE"
        await engine.dispose()

    run(scenario())


def test_math_solution_rejects_explicit_text_model(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "text-only", capabilities=["text"])
            await db.commit()
            monkeypatch.setattr(ai_settings(), "ocr_vision_model", "text-only")
            monkeypatch.setattr(
                math_solution.providers, "upstream_configured", _fake_upstream_configured
            )
            with pytest.raises(UpstreamError) as excinfo:
                await math_solution.vision_model(db, plan="free")
            assert excinfo.value.code == "AI_NO_PROVIDER"
        await engine.dispose()

    run(scenario())


def test_math_solution_explicit_rejects_empty_capabilities(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "unknown-caps", capabilities=[])
            await db.commit()
            monkeypatch.setattr(ai_settings(), "ocr_vision_model", "unknown-caps")
            monkeypatch.setattr(
                math_solution.providers, "upstream_configured", _fake_upstream_configured
            )
            with pytest.raises(UpstreamError) as excinfo:
                await math_solution.vision_model(db, plan="free")
            assert excinfo.value.code == "AI_NO_PROVIDER"
        await engine.dispose()

    run(scenario())


def test_math_solution_selects_vision_capability_not_text(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "a-text", capabilities=["text"])
            _add_model(db, "z-vision", capabilities=["vision"])
            await db.commit()
            monkeypatch.setattr(ai_settings(), "ocr_vision_model", "")
            monkeypatch.setattr(ai_settings(), "default_model", "a-text")
            monkeypatch.setattr(
                math_solution.providers, "upstream_configured", _fake_upstream_configured
            )
            assert await math_solution.vision_model(db, plan="free") == "z-vision"
        await engine.dispose()

    run(scenario())


def test_math_solution_respects_plan_for_vision(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "vision-premium", capabilities=["vision"], min_plan="premium")
            await db.commit()
            monkeypatch.setattr(ai_settings(), "ocr_vision_model", "")
            monkeypatch.setattr(
                math_solution.providers, "upstream_configured", _fake_upstream_configured
            )
            with pytest.raises(UpstreamError) as excinfo:
                await math_solution.vision_model(db, plan="free")
            assert excinfo.value.code == "AI_NO_PROVIDER"
        await engine.dispose()

    run(scenario())


def test_ocr_explicit_model_requires_vision_capability(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "text-only", capabilities=["text"])
            await db.commit()
            monkeypatch.setattr(ai_settings(), "ocr_mode", "vision")
            monkeypatch.setattr(ai_settings(), "ocr_vision_model", "text-only")
            monkeypatch.setattr(ocr.providers, "upstream_configured", _fake_upstream_configured)
            with pytest.raises(ocr.OcrError) as excinfo:
                await ocr.resolve_engine_for(db, "free")
            assert excinfo.value.code == "AI_MODEL_UNAVAILABLE"
        await engine.dispose()

    run(scenario())


def test_ocr_explicit_model_rejects_empty_capabilities(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "unknown-caps", capabilities=[])
            await db.commit()
            monkeypatch.setattr(ai_settings(), "ocr_mode", "vision")
            monkeypatch.setattr(ai_settings(), "ocr_vision_model", "unknown-caps")
            monkeypatch.setattr(ocr.providers, "upstream_configured", _fake_upstream_configured)
            with pytest.raises(ocr.OcrError) as excinfo:
                await ocr.resolve_engine_for(db, "free")
            assert excinfo.value.code == "AI_MODEL_UNAVAILABLE"
        await engine.dispose()

    run(scenario())


def test_ocr_empty_explicit_model_selects_vision_capability(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "a-text", capabilities=["text"])
            _add_model(db, "z-vision", capabilities=["vision"])
            await db.commit()
            monkeypatch.setattr(ai_settings(), "ocr_mode", "vision")
            monkeypatch.setattr(ai_settings(), "ocr_vision_model", "")
            monkeypatch.setattr(ai_settings(), "default_model", "a-text")
            monkeypatch.setattr(ocr.providers, "upstream_configured", _fake_upstream_configured)
            assert await ocr.resolve_engine_for(db, "free") == ("vision", "z-vision")
        await engine.dispose()

    run(scenario())


def test_ocr_reports_missing_vision_model(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "text-only", capabilities=["text"])
            await db.commit()
            monkeypatch.setattr(ai_settings(), "ocr_mode", "vision")
            monkeypatch.setattr(ai_settings(), "ocr_vision_model", "")
            monkeypatch.setattr(ocr.providers, "upstream_configured", _fake_upstream_configured)
            with pytest.raises(ocr.OcrError) as excinfo:
                await ocr.resolve_engine_for(db, "free")
            assert excinfo.value.code == "AI_MODEL_UNAVAILABLE"
        await engine.dispose()

    run(scenario())


def test_ocr_explicit_model_does_not_fall_back_to_tencent(monkeypatch):
    from app.core.config import settings

    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "vision-db", capabilities=["vision"])
            await db.commit()
            monkeypatch.setattr(ai_settings(), "ocr_mode", "auto")
            monkeypatch.setattr(ai_settings(), "ocr_vision_model", "vision-db")
            monkeypatch.setattr(settings, "tencent_ocr_secret_id", "id")
            monkeypatch.setattr(settings, "tencent_ocr_secret_key", "key")

            async def not_configured():
                return False

            monkeypatch.setattr(ocr.providers, "upstream_configured", not_configured)
            with pytest.raises(ocr.OcrError) as excinfo:
                await ocr.resolve_engine_for(db, "free")
            assert excinfo.value.code == "AI_NO_PROVIDER"
        await engine.dispose()

    run(scenario())


def test_ocr_explicit_model_respects_plan(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "vision-premium", capabilities=["vision"], min_plan="premium")
            await db.commit()
            monkeypatch.setattr(ai_settings(), "ocr_mode", "vision")
            monkeypatch.setattr(ai_settings(), "ocr_vision_model", "vision-premium")
            monkeypatch.setattr(ocr.providers, "upstream_configured", _fake_upstream_configured)
            with pytest.raises(ocr.OcrError) as excinfo:
                await ocr.resolve_engine_for(db, "free")
            assert excinfo.value.code == "AI_MODEL_UNAVAILABLE"
        await engine.dispose()

    run(scenario())


def test_math_solution_explicit_model_respects_plan(monkeypatch):
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "vision-premium", capabilities=["vision"], min_plan="premium")
            await db.commit()
            monkeypatch.setattr(ai_settings(), "ocr_vision_model", "vision-premium")
            monkeypatch.setattr(
                math_solution.providers, "upstream_configured", _fake_upstream_configured
            )
            with pytest.raises(UpstreamError) as excinfo:
                await math_solution.vision_model(db, plan="free")
            assert excinfo.value.code == "AI_NO_PROVIDER"
        await engine.dispose()

    run(scenario())


def _upload_courseware(client):
    response = client.post(
        API,
        headers=STUDENT,
        files={"file": ("ask.html", b"<html><body><p>page text</p></body></html>", "text/html")},
        data={"title": "ask"},
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["courseware"]["id"]


def test_courseware_ask_uses_enabled_resolved_default(client, monkeypatch):
    seed_models(
        {"name": "disabled-default", "enabled": False, "capabilities": ["text"]},
        {"name": "enabled-chat", "capabilities": ["text"]},
    )
    monkeypatch.setattr(ai_settings(), "default_model", "disabled-default")
    captured = []

    async def completion(payload, invocation=None):
        captured.append(payload)
        answer = {
            "answer": "ok",
            "references": [],
            "blackboard": {"title": "t", "steps": [], "pointers": []},
        }
        return {"choices": [{"message": {"content": json.dumps(answer, ensure_ascii=False)}}]}

    monkeypatch.setattr(providers, "chat_completion", completion)
    courseware_id = _upload_courseware(client)
    response = client.post(
        f"{API}/{courseware_id}/ask",
        headers=STUDENT,
        json={"question": "what", "page": 1},
    )
    assert response.status_code == 200, response.text
    assert captured[0]["model"] == "enabled-chat"


def test_courseware_ask_stops_when_no_default_model(client, monkeypatch):
    clear_models()
    monkeypatch.setattr(ai_settings(), "default_model", "")
    monkeypatch.setattr(ai_settings(), "models", "")

    async def completion(payload, invocation=None):
        raise AssertionError("upstream must not be called")

    monkeypatch.setattr(providers, "chat_completion", completion)
    courseware_id = _upload_courseware(client)
    response = client.post(
        f"{API}/{courseware_id}/ask",
        headers=STUDENT,
        json={"question": "what", "page": 1},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_MODEL_UNAVAILABLE"


def test_math_lab_uses_enabled_resolved_default(client, monkeypatch):
    seed_models(
        {"name": "disabled-default", "enabled": False, "capabilities": ["text"]},
        {"name": "enabled-chat", "capabilities": ["text"]},
    )
    monkeypatch.setattr(ai_settings(), "default_model", "disabled-default")
    captured = []

    async def completion(payload, invocation=None):
        captured.append(payload)
        answer = {
            "answer": "ok",
            "proposal": {
                "functions": [
                    {"expression": "sin(x)", "color": "#876044", "visible": True}
                ],
                "xRange": [-6.28, 6.28],
                "yRange": [-2, 2],
            },
        }
        return {"choices": [{"message": {"content": json.dumps(answer, ensure_ascii=False)}}]}

    monkeypatch.setattr(providers, "chat_completion", completion)
    response = client.post(
        "/api/v1/math/lab/ask",
        headers=STUDENT,
        json={
            "mode": "plot",
            "question": "add cos",
            "state": {
                "functions": [{"expression": "sin(x)", "color": "#876044", "visible": True}],
                "xRange": [-6.28, 6.28],
                "yRange": [-2, 2],
            },
        },
    )
    assert response.status_code == 200, response.text
    assert captured[0]["model"] == "enabled-chat"


def test_math_lab_stops_when_no_default_model(client, monkeypatch):
    clear_models()
    monkeypatch.setattr(ai_settings(), "default_model", "")
    monkeypatch.setattr(ai_settings(), "models", "")

    async def completion(payload, invocation=None):
        raise AssertionError("upstream must not be called")

    monkeypatch.setattr(providers, "chat_completion", completion)
    response = client.post(
        "/api/v1/math/lab/ask",
        headers=STUDENT,
        json={
            "mode": "calculator",
            "question": "check",
            "state": {"expression": "sin(30)", "angleMode": "deg"},
        },
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_MODEL_UNAVAILABLE"


def test_admin_status_shows_resolved_default_not_disabled(client, monkeypatch):
    seed_models(
        {"name": "z-disabled-default", "enabled": False, "capabilities": ["text"]},
        {"name": "a-enabled-chat", "capabilities": ["text"]},
    )
    monkeypatch.setattr(ai_settings(), "default_model", "z-disabled-default")
    monkeypatch.setattr(ai_settings(), "models", "z-disabled-default,a-enabled-chat")
    response = client.get("/api/v1/admin/status", headers=OWNER)
    assert response.status_code == 200, response.text
    assert response.json()["ai"]["defaultModel"] == "a-enabled-chat"


def test_admin_status_ocr_engine_uses_db_vision_model(client, monkeypatch):
    from cryptography.fernet import Fernet

    from app.ai.provider_crypto import encrypt_key
    from app.models.ai import AiProvider

    monkeypatch.setattr(ai_settings(), "master_key", Fernet.generate_key().decode("ascii"))

    async def configure():
        async with SessionLocal() as db:
            _add_model(db, "vision-db", capabilities=["vision"])
            db.add(
                AiProvider(
                    name="db-only-vision",
                    base_url="https://vision.invalid/v1",
                    key_encrypted=encrypt_key("db-only-key"),
                    key_hint="db",
                    enabled=True,
                )
            )
            await db.commit()

    asyncio.run(configure())
    monkeypatch.setattr(ai_settings(), "ocr_mode", "auto")
    monkeypatch.setattr(ai_settings(), "ocr_vision_model", "")
    monkeypatch.setattr(ai_settings(), "upstream_api_key", "")
    response = client.get("/api/v1/admin/status", headers=OWNER)
    assert response.status_code == 200, response.text
    assert response.json()["ai"]["ocrEngine"] == "vision"


def test_resolver_ignores_disabled_default_before_consumers():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            _add_model(db, "z-disabled-default", enabled=False, capabilities=["text"])
            _add_model(db, "a-enabled-chat", capabilities=["text"])
            await db.commit()
            from app.ai import registry

            assert (
                await registry.resolve_default_model(db, plan="free") == "a-enabled-chat"
            )
            assert (
                await registry.resolve_default_model(db, plan="free", capability="vision")
                is None
            )
        await engine.dispose()

    run(scenario())
