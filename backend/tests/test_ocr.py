import pytest

from app.ai import ocr
from app.ai.config import ai_settings
from app.ai.providers import UpstreamError
from app.core.config import settings
from tests._ai_db import add_user, make_session, prepare, run


@pytest.fixture()
def vision_ready(monkeypatch: pytest.MonkeyPatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "upstream_api_key", "sk-test")
    monkeypatch.setattr(ai, "ocr_mode", "auto")
    return ai


def test_resolve_engine_prefers_vision(vision_ready):
    engine, model = ocr.resolve_engine()
    assert engine == "vision"
    assert model == vision_ready.default_model


def test_resolve_engine_uses_configured_vision_model(vision_ready, monkeypatch):
    monkeypatch.setattr(vision_ready, "ocr_vision_model", "vision-x")
    monkeypatch.setattr(vision_ready, "models", "vision-x")
    engine, model = ocr.resolve_engine()
    assert (engine, model) == ("vision", "vision-x")


def test_resolve_engine_falls_back_to_tencent(monkeypatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "ocr_mode", "auto")
    monkeypatch.setattr(ai, "upstream_api_key", "")
    monkeypatch.setattr(settings, "tencent_ocr_secret_id", "id")
    monkeypatch.setattr(settings, "tencent_ocr_secret_key", "key")
    engine, model = ocr.resolve_engine()
    assert (engine, model) == ("tencent", ocr.TENCENT_ENGINE)


def test_resolve_engine_no_provider(monkeypatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "ocr_mode", "auto")
    monkeypatch.setattr(ai, "upstream_api_key", "")
    monkeypatch.setattr(settings, "tencent_ocr_secret_id", "")
    monkeypatch.setattr(settings, "tencent_ocr_secret_key", "")
    with pytest.raises(ocr.OcrError) as excinfo:
        ocr.resolve_engine()
    assert excinfo.value.code == "AI_NO_PROVIDER"


def test_resolve_engine_vision_mode_without_upstream(monkeypatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "ocr_mode", "vision")
    monkeypatch.setattr(ai, "upstream_api_key", "")
    monkeypatch.setattr(settings, "tencent_ocr_secret_id", "id")
    monkeypatch.setattr(settings, "tencent_ocr_secret_key", "key")
    with pytest.raises(ocr.OcrError) as excinfo:
        ocr.resolve_engine()
    assert excinfo.value.code == "AI_NO_PROVIDER"


def test_vision_success_bills_tokens(vision_ready, monkeypatch):
    from sqlalchemy import select

    from app.ai import quota
    from app.ai.gateway import Principal
    from app.models.ai import AiUsageLog

    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            principal = Principal(user_id=user_id, role=user_role, plan="free")

            async def fake_completion(payload, invocation=None):
                assert payload["model"] == vision_ready.default_model
                image_url = payload["messages"][0]["content"][1]["image_url"]["url"]
                assert image_url.startswith("data:image/png;base64,")
                return {
                    "choices": [{"message": {"content": "识别出的文本"}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 1500},
                }

            monkeypatch.setattr(ocr.providers, "chat_completion", fake_completion)
            result = await ocr.recognize(db, principal, b"image-bytes", "image/png", "req-1")
            assert result["text"] == "识别出的文本"
            assert result["engine"] == vision_ready.default_model
            assert result["units"] == 2

            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == 2
            log = (await db.scalars(select(AiUsageLog))).one()
            assert log.endpoint == "ocr"
            assert log.status == "success"
            assert log.total_tokens == 1500
            assert log.units == 2
        await engine.dispose()

    run(scenario())


def test_tencent_success_bills_fixed_credits(monkeypatch):
    from sqlalchemy import select

    from app.ai import quota
    from app.ai.gateway import Principal
    from app.models.ai import AiUsageLog

    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            principal = Principal(user_id=user_id, role=user_role, plan="free")

            ai = ai_settings()
            monkeypatch.setattr(ai, "upstream_api_key", "")
            monkeypatch.setattr(ai, "ocr_mode", "tencent")
            monkeypatch.setattr(settings, "tencent_ocr_secret_id", "id")
            monkeypatch.setattr(settings, "tencent_ocr_secret_key", "key")

            async def fake_post(payload):
                assert "ImageBase64" in payload
                return {
                    "Response": {
                        "TextDetections": [
                            {"DetectedText": "第一行"},
                            {"DetectedText": "第二行"},
                        ],
                        "RequestId": "x",
                    }
                }

            monkeypatch.setattr(ocr, "_tencent_post", fake_post)
            result = await ocr.recognize(db, principal, b"image-bytes", "image/jpeg", "req-2")
            assert result["text"] == "第一行\n第二行"
            assert result["engine"] == "tencent_ocr"
            assert result["units"] == ai.af_ocr_fixed

            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == ai.af_ocr_fixed
            log = (await db.scalars(select(AiUsageLog))).one()
            assert log.endpoint == "ocr"
            assert log.model == "tencent_ocr"
            assert log.units == ai.af_ocr_fixed
        await engine.dispose()

    run(scenario())


def test_upstream_failure_zero_output_not_charged(vision_ready, monkeypatch):
    from sqlalchemy import select

    from app.ai import quota
    from app.ai.gateway import Principal
    from app.models.ai import AiUsageLog

    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            principal = Principal(user_id=user_id, role=user_role, plan="free")

            async def failing_completion(payload, invocation=None):
                raise UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)

            monkeypatch.setattr(ocr.providers, "chat_completion", failing_completion)
            with pytest.raises(ocr.OcrError) as excinfo:
                await ocr.recognize(db, principal, b"image-bytes", "image/png", "req-3")
            assert excinfo.value.code == "AI_UPSTREAM_UNAVAILABLE"

            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == 0
            log = (await db.scalars(select(AiUsageLog))).one()
            assert log.status == "error"
            assert log.error_code == "AI_UPSTREAM_UNAVAILABLE"
            assert log.units == 0
        await engine.dispose()

    run(scenario())


def test_quota_exceeded_rejected_before_upstream(vision_ready, monkeypatch):
    from app.ai import quota
    from app.ai.gateway import Principal

    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            await quota.set_user_limit(db, user_id, 0)
            principal = Principal(user_id=user_id, role=user_role, plan="free")

            async def no_call(payload, invocation=None):
                raise AssertionError("upstream must not be called")

            monkeypatch.setattr(ocr.providers, "chat_completion", no_call)
            with pytest.raises(ocr.OcrError) as excinfo:
                await ocr.recognize(db, principal, b"image-bytes", "image/png", "req-4")
            assert excinfo.value.code == "AI_QUOTA_EXCEEDED"
            assert excinfo.value.status_code == 429
            assert excinfo.value.limit == 0
        await engine.dispose()

    run(scenario())


def test_validation_rejects_bad_mime_and_size(monkeypatch):
    from app.ai.gateway import Principal

    ai = ai_settings()
    monkeypatch.setattr(ai, "ocr_max_image_bytes", 8)

    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            principal = Principal(user_id=user_id, role=user_role, plan="free")

            with pytest.raises(ocr.OcrError) as excinfo:
                await ocr.recognize(db, principal, b"x", "image/gif", "req-5")
            assert excinfo.value.code == "AI_UNSUPPORTED_MEDIA"

            with pytest.raises(ocr.OcrError) as excinfo:
                await ocr.recognize(db, principal, b"x" * 9, "image/png", "req-6")
            assert excinfo.value.code == "AI_OCR_IMAGE_TOO_LARGE"
        await engine.dispose()

    run(scenario())


def test_tencent_cancel_releases_slot_and_reservation(monkeypatch):
    import asyncio

    from sqlalchemy import select

    from app.ai import quota
    from app.ai.gateway import Principal
    from app.models.ai import AiQuotaReservation, AiUsageLog

    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            principal = Principal(user_id=user_id, role=user_role, plan="free")
            ai = ai_settings()
            monkeypatch.setattr(ai, "upstream_api_key", "")
            monkeypatch.setattr(ai, "ocr_mode", "tencent")
            monkeypatch.setattr(settings, "tencent_ocr_secret_id", "id")
            monkeypatch.setattr(settings, "tencent_ocr_secret_key", "key")
            entered = asyncio.Event()
            hang = asyncio.Event()

            async def slow_post(payload):
                entered.set()
                await hang.wait()
                return {"Response": {"TextDetections": []}}

            monkeypatch.setattr(ocr, "_tencent_post", slow_post)
            from app.ai import gateway

            baseline = gateway._get_slots().in_use
            task = asyncio.create_task(
                ocr.recognize(db, principal, b"image-bytes", "image/png", "req-cancel")
            )
            await asyncio.wait_for(entered.wait(), 5)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert gateway._get_slots().in_use == baseline
            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == 0
            log = (await db.scalars(select(AiUsageLog))).one()
            assert log.status == "cancelled"
            assert log.charged_units == 0
            reservation = (await db.scalars(select(AiQuotaReservation))).one()
            assert reservation.status == "settled"
            assert reservation.charged_units == 0
        await engine.dispose()

    run(scenario())
