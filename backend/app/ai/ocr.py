from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import billing, providers, quota, registry, usage
from app.ai.config import ai_settings
from app.ai.providers import UpstreamError
from app.core.config import settings

ALLOWED_MIME = frozenset({"image/jpeg", "image/png", "image/webp"})

TENCENT_HOST = "ocr.tencentcloudapi.com"
TENCENT_SERVICE = "ocr"
TENCENT_ACTION = "GeneralBasicOCR"
TENCENT_VERSION = "2018-11-19"
TENCENT_ENGINE = "tencent_ocr"


class OcrError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        used: int | None = None,
        limit: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.used = used
        self.limit = limit


def resolve_engine() -> tuple[str, str]:
    ai = ai_settings()
    mode = (ai.ocr_mode or "auto").strip().lower()
    if mode in ("auto", "vision") and ai.upstream_api_key:
        model = (ai.ocr_vision_model or "").strip() or ai.default_model
        if model in ai.model_allowlist:
            return "vision", model
    if mode == "vision":
        raise OcrError("AI_NO_PROVIDER", "no vision model configured", 503)
    if mode in ("auto", "tencent"):
        if settings.tencent_ocr_secret_id and settings.tencent_ocr_secret_key:
            return "tencent", TENCENT_ENGINE
        if mode == "tencent":
            raise OcrError("AI_NO_PROVIDER", "tencent ocr credentials missing", 503)
    raise OcrError("AI_NO_PROVIDER", "no ocr provider configured", 503)


def _vision_from_row(row, name: str, plan: str | None) -> str:
    capabilities = set(row.capabilities or []) if row is not None else set()
    if row is None or not row.enabled or "vision" not in capabilities:
        raise OcrError(
            "AI_MODEL_UNAVAILABLE", "configured vision model is not enabled", 503
        )
    if (
        plan is not None
        and row.min_plan is not None
        and quota.PLAN_RANK.get(plan, 0) < quota.PLAN_RANK.get(row.min_plan, 0)
    ):
        raise OcrError(
            "AI_MODEL_UNAVAILABLE", "configured vision model is not available for this plan", 503
        )
    return name


async def _vision_model(db: AsyncSession, plan: str | None) -> str | None:
    ai = ai_settings()
    explicit = (ai.ocr_vision_model or "").strip()
    if explicit:
        if await registry.model_count(db) == 0:
            if explicit not in ai.model_allowlist:
                raise OcrError(
                    "AI_MODEL_UNAVAILABLE", "configured vision model is not enabled", 503
                )
            return explicit
        return _vision_from_row(await registry.get_model(db, explicit), explicit, plan)
    model = await registry.resolve_default_model(db, plan=plan, capability="vision")
    if model:
        return model
    if await registry.model_count(db) == 0:
        legacy = (ai.default_model or "").strip()
        if legacy and legacy in ai.model_allowlist:
            return legacy
    return None


async def resolve_engine_for(
    db: AsyncSession, plan: str | None = None
) -> tuple[str, str]:
    ai = ai_settings()
    mode = (ai.ocr_mode or "auto").strip().lower()
    tencent_ready = bool(settings.tencent_ocr_secret_id and settings.tencent_ocr_secret_key)
    if mode in ("auto", "vision"):
        if (ai.ocr_vision_model or "").strip():
            model = await _vision_model(db, plan)
            if not await providers.upstream_configured():
                raise OcrError("AI_NO_PROVIDER", "vision upstream is not configured", 503)
            return "vision", model
        elif await providers.upstream_configured():
            model = await _vision_model(db, plan)
            if model:
                return "vision", model
        if mode == "vision":
            raise OcrError("AI_MODEL_UNAVAILABLE", "no enabled vision model configured", 503)
    if mode in ("auto", "tencent"):
        if tencent_ready:
            return "tencent", TENCENT_ENGINE
        if mode == "tencent":
            raise OcrError("AI_NO_PROVIDER", "tencent ocr credentials missing", 503)
    raise OcrError("AI_NO_PROVIDER", "no ocr provider configured", 503)


def _vision_payload(content: bytes, mime: str, model: str) -> dict[str, Any]:
    encoded = base64.b64encode(content).decode("ascii")
    return {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": ai_settings().ocr_vision_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}},
                ],
            }
        ],
    }


async def _tencent_post(payload: dict[str, Any]) -> dict[str, Any]:
    secret_id = settings.tencent_ocr_secret_id
    secret_key = settings.tencent_ocr_secret_key
    region = settings.tencent_ocr_region or "ap-guangzhou"
    timestamp = int(time.time())
    date = datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%d")
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    hashed_payload = hashlib.sha256(body).hexdigest()
    canonical_request = (
        f"POST\n/\n\ncontent-type:application/json\nhost:{TENCENT_HOST}\n"
        f"x-tc-action:{TENCENT_ACTION.lower()}\n\ncontent-type;host;x-tc-action\n{hashed_payload}"
    )
    credential_scope = f"{date}/{TENCENT_SERVICE}/tc3_request"
    string_to_sign = (
        f"TC3-HMAC-SHA256\n{timestamp}\n{credential_scope}\n"
        f"{hashlib.sha256(canonical_request.encode('utf-8')).hexdigest()}"
    )

    def _hmac(key: bytes, message: str) -> bytes:
        return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()

    k_date = _hmac(("TC3" + secret_key).encode("utf-8"), date)
    k_service = _hmac(k_date, TENCENT_SERVICE)
    k_signing = _hmac(k_service, "tc3_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    authorization = (
        f"TC3-HMAC-SHA256 Credential={secret_id}/{credential_scope}, "
        f"SignedHeaders=content-type;host;x-tc-action, Signature={signature}"
    )
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(ai_settings().request_timeout_s, connect=10.0)
        ) as client:
            response = await client.post(
                f"https://{TENCENT_HOST}/",
                content=body,
                headers={
                    "Authorization": authorization,
                    "Content-Type": "application/json",
                    "Host": TENCENT_HOST,
                    "X-TC-Action": TENCENT_ACTION,
                    "X-TC-Timestamp": str(timestamp),
                    "X-TC-Version": TENCENT_VERSION,
                    "X-TC-Region": region,
                },
            )
    except httpx.TimeoutException as exc:
        raise OcrError("AI_UPSTREAM_TIMEOUT", "ocr upstream timeout", 504) from None
    except Exception as exc:
        raise OcrError("AI_UPSTREAM_UNAVAILABLE", "ocr upstream unavailable", 502) from None
    if response.status_code != 200:
        raise OcrError("AI_UPSTREAM_UNAVAILABLE", "ocr upstream unavailable", 502)
    try:
        parsed = response.json()
    except ValueError:
        raise OcrError("AI_UPSTREAM_ERROR", "unexpected ocr upstream response", 502) from None
    if not isinstance(parsed, dict):
        raise OcrError("AI_UPSTREAM_ERROR", "unexpected ocr upstream response", 502)
    return parsed


async def _tencent_recognize(content: bytes) -> str:
    body = await _tencent_post({"ImageBase64": base64.b64encode(content).decode("ascii")})
    response = body.get("Response")
    if not isinstance(response, dict) or isinstance(response.get("Error"), dict):
        raise OcrError("AI_UPSTREAM_ERROR", "ocr upstream rejected the request", 502)
    detections = response.get("TextDetections")
    if not isinstance(detections, list):
        raise OcrError("AI_UPSTREAM_ERROR", "unexpected ocr upstream response", 502)
    lines: list[str] = []
    for item in detections:
        if isinstance(item, dict) and isinstance(item.get("DetectedText"), str):
            lines.append(item["DetectedText"])
    return "\n".join(lines)


def _validate(content: bytes, mime: str) -> None:
    if (mime or "").lower() not in ALLOWED_MIME:
        raise OcrError("AI_UNSUPPORTED_MEDIA", "only jpeg, png and webp images are supported")
    if not content:
        raise OcrError("AI_UNSUPPORTED_MEDIA", "empty image")
    if len(content) > ai_settings().ocr_max_image_bytes:
        raise OcrError(
            "AI_OCR_IMAGE_TOO_LARGE",
            f"image exceeds {ai_settings().ocr_max_image_bytes // (1024 * 1024)} MB limit",
        )


async def recognize(
    db: AsyncSession, principal, content: bytes, mime: str, request_id: str
) -> dict[str, Any]:
    _validate(content, mime)
    ai = ai_settings()
    if not await billing.rate_limited(f"ocr:{principal.user_id}", ai.ocr_rate_limit_per_minute):
        raise OcrError("AI_RATE_LIMITED", "too many ocr requests", 429)
    allowed, used, limit = await quota.peek(db, principal.user_id, principal.plan)
    if not allowed:
        raise OcrError("AI_QUOTA_EXCEEDED", "monthly quota exceeded", 429, used=used, limit=limit)

    engine, model = await resolve_engine_for(db, principal.plan)
    started = time.monotonic()
    invocation = None
    try:
        if engine == "vision":
            payload = _vision_payload(content, mime, model)
            try:
                invocation = await billing.prepare(
                    db,
                    principal,
                    request_id,
                    payload=payload,
                    endpoint="ocr",
                    started=started,
                )
            except quota.QuotaError as exc:
                raise OcrError(
                    exc.code, exc.message, exc.status_code, used=exc.used, limit=exc.limit
                ) from None
            except UpstreamError as exc:
                raise OcrError(exc.code, exc.message, exc.status_code) from None
            body = await providers.chat_completion(payload, invocation=invocation)
            text = usage.answer_text(body)
            tokens = usage.token_fields(body.get("usage"))
            units = await billing.settle(
                db,
                principal,
                request_id,
                model=model,
                endpoint="ocr",
                status="success",
                started=started,
                tokens=tokens,
                completion_chars=len(text),
                invocation=invocation,
            )
        else:
            try:
                invocation = await billing.prepare_fixed(
                    db,
                    principal,
                    request_id,
                    units=ai.af_ocr_fixed,
                    model=TENCENT_ENGINE,
                    endpoint="ocr",
                    started=started,
                )
            except quota.QuotaError as exc:
                raise OcrError(
                    exc.code, exc.message, exc.status_code, used=exc.used, limit=exc.limit
                ) from None
            text = await _tencent_recognize(content)
            units = await billing.settle(
                db,
                principal,
                request_id,
                model=TENCENT_ENGINE,
                endpoint="ocr",
                status="success",
                started=started,
                completion_chars=len(text),
                fixed_units=ai.af_ocr_fixed,
                invocation=invocation,
            )
    except UpstreamError as exc:
        if invocation is not None:
            await billing.settle(
                db,
                principal,
                request_id,
                model=model,
                endpoint="ocr",
                status="error",
                error_code=exc.code,
                started=started,
                fixed_units=0 if invocation.fixed_units is not None else None,
                invocation=invocation,
            )
        raise OcrError(exc.code, exc.message, exc.status_code) from None
    except OcrError as exc:
        if invocation is not None:
            await billing.settle(
                db,
                principal,
                request_id,
                model=model,
                endpoint="ocr",
                status="error",
                error_code=exc.code,
                started=started,
                fixed_units=0 if invocation.fixed_units is not None else None,
                invocation=invocation,
            )
        raise
    except asyncio.CancelledError:
        if invocation is not None:
            await billing.settle(
                db,
                principal,
                request_id,
                model=model,
                endpoint="ocr",
                status="cancelled",
                error_code="CancelledError",
                started=started,
                fixed_units=0 if invocation.fixed_units is not None else None,
                invocation=invocation,
            )
        raise
    except BaseException as exc:
        if invocation is not None:
            await billing.finish(
                db, invocation, status="error", error_code=type(exc).__name__
            )
        raise
    return {"text": text, "engine": model if engine == "vision" else TENCENT_ENGINE, "units": units}
