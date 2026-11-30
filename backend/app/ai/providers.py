from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, AsyncGenerator

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import usage
from app.ai.config import ai_settings
from app.ai.provider_crypto import ProviderKeyError, decrypt_key
from app.ai.registry import env_model_rate
from app.db.engine import SessionLocal
from app.models.ai import AiModel, AiProvider

RETRYABLE_CODES = {"AI_UPSTREAM_TIMEOUT", "AI_UPSTREAM_UNAVAILABLE", "AI_UPSTREAM_RATE_LIMITED"}
DISCOVERY_TIMEOUT_S = 15.0
DISCOVERY_MAX_BYTES = 1024 * 1024
DISCOVERY_MAX_ITEMS = 500

_ERROR_MESSAGES = {
    "AI_UPSTREAM_TIMEOUT": "upstream timeout",
    "AI_UPSTREAM_UNAVAILABLE": "upstream unavailable",
    "AI_UPSTREAM_RATE_LIMITED": "upstream rate limited",
    "AI_UPSTREAM_REJECTED": "upstream rejected the request",
    "AI_UPSTREAM_ERROR": "upstream error",
    "AI_NO_PROVIDER": "no upstream configured",
    "AI_NO_MODEL_CONFIGURED": "no enabled AI model is configured",
    "AI_MODEL_REQUIRED": "model is required",
    "AI_MODEL_NOT_BOUND": "model is not bound to an enabled upstream",
    "AI_REASONING_UNSUPPORTED": "model does not support the requested reasoning effort",
    "AI_BAD_REQUEST": "body must be a JSON object",
    "AI_TOOLS_UNSUPPORTED": "tool calling is restricted to Coach",
    "AI_MODEL_NOT_ALLOWED": "model is not in the allowlist",
    "AI_CONTEXT_TOO_LARGE": "prompt exceeds the model context window",
    "AI_MAX_TOKENS_INVALID": "max tokens is outside the model limits",
    "AI_MESSAGE_TOO_LARGE": "message text exceeds the limit",
}


class UpstreamError(Exception):
    def __init__(self, code: str, status_code: int = 502):
        super().__init__(code)
        self.code = code
        self.message = _ERROR_MESSAGES.get(code, _ERROR_MESSAGES["AI_UPSTREAM_ERROR"])
        self.status_code = status_code


@dataclass(frozen=True)
class ProviderCandidate:
    id: int | None
    base_url: str
    api_key: str
    name: str | None = None


@dataclass(frozen=True)
class ModelRoute:
    candidates: tuple[ProviderCandidate, ...]
    upstream_model: str
    capabilities: frozenset[str] = frozenset()
    reasoning_efforts: tuple[str, ...] = ()
    default_reasoning_effort: str | None = None
    model_id: int | None = None
    model_name: str | None = None
    provider_id: int | None = None
    provider_name: str | None = None
    rate: float = 1.0
    context_window: int | None = None
    max_output_tokens: int | None = None
    rating_target_id: int | None = None


def _client(candidate: ProviderCandidate) -> httpx.AsyncClient:
    settings = ai_settings()
    return httpx.AsyncClient(
        base_url=candidate.base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {candidate.api_key}"},
        timeout=httpx.Timeout(settings.request_timeout_s, connect=10.0),
    )


def _discovery_client(candidate: ProviderCandidate) -> httpx.AsyncClient:
    timeout = min(max(ai_settings().request_timeout_s, 1.0), DISCOVERY_TIMEOUT_S)
    return httpx.AsyncClient(
        base_url=candidate.base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {candidate.api_key}"},
        timeout=httpx.Timeout(timeout, connect=min(timeout, 5.0)),
        follow_redirects=False,
    )


def _translate_http(status_code: int) -> UpstreamError:
    if status_code == 429:
        return UpstreamError("AI_UPSTREAM_RATE_LIMITED", 429)
    if status_code in (401, 403):
        return UpstreamError("AI_UPSTREAM_REJECTED", 502)
    if status_code >= 500:
        return UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)
    return UpstreamError("AI_UPSTREAM_ERROR", 502)


def _translate_exception(exc: Exception) -> UpstreamError:
    if isinstance(exc, httpx.TimeoutException):
        return UpstreamError("AI_UPSTREAM_TIMEOUT", 504)
    if isinstance(exc, httpx.HTTPError):
        return UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)
    return UpstreamError("AI_UPSTREAM_ERROR", 502)


def _env_candidate() -> ProviderCandidate | None:
    settings = ai_settings()
    if not settings.upstream_api_key or not settings.upstream_base_url.strip():
        return None
    return ProviderCandidate(
        id=None,
        base_url=settings.upstream_base_url,
        api_key=settings.upstream_api_key,
    )


def _candidate_from_row(row: AiProvider) -> ProviderCandidate | None:
    try:
        api_key = decrypt_key(row.key_encrypted)
    except ProviderKeyError:
        return None
    return ProviderCandidate(id=row.id, base_url=row.base_url, api_key=api_key, name=row.name)


async def resolve_route(
    db: AsyncSession, model: str, *, require_channel: bool = True
) -> ModelRoute:
    """Resolve a platform model id to exactly one bound upstream.

    A model bound to a provider never fails over to another provider: an outage must
    surface instead of silently sending traffic to an upstream that was not bound.
    Unbound legacy rows keep working only for the historical single-upstream/env setup.
    """
    if not model:
        raise UpstreamError("AI_MODEL_REQUIRED", 400)
    row = await db.scalar(select(AiModel).where(AiModel.name == model))
    total = int(await db.scalar(select(func.count()).select_from(AiProvider)) or 0)
    enabled_rows = (
        list(
            (
                await db.scalars(
                    select(AiProvider)
                    .where(AiProvider.enabled.is_(True))
                    .order_by(AiProvider.priority, AiProvider.id)
                )
            ).all()
        )
        if total
        else []
    )
    if row is not None and not row.enabled:
        raise UpstreamError("AI_MODEL_NOT_ALLOWED", 400)

    if row is not None and row.provider_id is not None:
        provider = next((item for item in enabled_rows if item.id == row.provider_id), None)
        candidate = _candidate_from_row(provider) if provider is not None else None
        if candidate is None:
            raise UpstreamError("AI_MODEL_NOT_BOUND", 503)
        return _route_from_row(row, (candidate,), row.upstream_name)

    if row is not None:
        if (row.upstream_name or "").strip():
            raise UpstreamError("AI_MODEL_NOT_BOUND", 503)
        if total == 0:
            env = _env_candidate()
            if env is None:
                if require_channel:
                    raise UpstreamError("AI_NO_PROVIDER", 503)
                return _route_from_row(row, (), row.name)
            return _route_from_row(row, (env,), row.name)
        if total == 1 and len(enabled_rows) == 1:
            candidate = _candidate_from_row(enabled_rows[0])
            if candidate is None:
                raise UpstreamError("AI_MODEL_NOT_BOUND", 503)
            return _route_from_row(row, (candidate,), row.name)
        raise UpstreamError("AI_MODEL_NOT_BOUND", 503)

    if total == 0:
        env = _env_candidate()
        if env is None:
            if require_channel:
                raise UpstreamError("AI_NO_PROVIDER", 503)
            return ModelRoute(
                candidates=(),
                upstream_model=model,
                model_name=model,
                rate=env_model_rate(model),
            )
        return ModelRoute(
            candidates=(env,),
            upstream_model=model,
            model_name=model,
            rate=env_model_rate(model),
        )
    raise UpstreamError("AI_MODEL_NOT_BOUND", 503)


async def _resolve_model_route(model: str) -> ModelRoute:
    async with SessionLocal() as db:
        return await resolve_route(db, model)


def _route_from_row(
    row: AiModel, candidates: tuple[ProviderCandidate, ...], upstream: str | None
) -> ModelRoute:
    capabilities = row.capabilities if isinstance(row.capabilities, list) else []
    efforts = row.reasoning_efforts if isinstance(row.reasoning_efforts, list) else []
    default_effort = row.default_reasoning_effort
    if default_effort is not None and efforts and default_effort not in efforts:
        default_effort = None
    candidate = candidates[0] if candidates else None
    return ModelRoute(
        candidates=candidates,
        upstream_model=(upstream or "").strip() or row.name,
        capabilities=frozenset(str(item) for item in capabilities),
        reasoning_efforts=tuple(str(item) for item in efforts),
        default_reasoning_effort=default_effort,
        model_id=row.id,
        model_name=row.name,
        provider_id=candidate.id if candidate is not None else None,
        provider_name=candidate.name if candidate is not None else None,
        rate=float(row.rate) if row.rate and row.rate > 0 else 1.0,
        context_window=row.context_window,
        max_output_tokens=row.max_output_tokens,
    )


def _requested_reasoning_effort(payload: dict[str, Any]) -> str | None:
    for key in ("reasoning_effort", "reasoningEffort"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    reasoning = payload.get("reasoning")
    if isinstance(reasoning, dict):
        value = reasoning.get("effort")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _requested_reasoning_enabled(payload: dict[str, Any]) -> bool | None:
    value = payload.get("reasoningEnabled")
    if isinstance(value, bool):
        return value
    reasoning = payload.get("reasoning")
    if isinstance(reasoning, dict) and isinstance(reasoning.get("enabled"), bool):
        return reasoning["enabled"]
    return None


def _apply_thinking_toggle(body: dict[str, Any], route: ModelRoute, enabled: bool | None) -> None:
    if "thinking_toggle" not in route.capabilities or enabled is None:
        return
    body["thinking"] = {"type": "enabled" if enabled else "disabled"}


def _apply_route(payload: dict[str, Any], route: ModelRoute) -> dict[str, Any]:
    body = dict(payload)
    body.pop("reasoningEffort", None)
    body.pop("reasoningEnabled", None)
    requested = _requested_reasoning_effort(payload)
    enabled = _requested_reasoning_enabled(payload)
    supports_reasoning = "reasoning" in route.capabilities
    has_thinking_toggle = "thinking_toggle" in route.capabilities
    if enabled is True and not has_thinking_toggle:
        raise UpstreamError("AI_REASONING_UNSUPPORTED", 400)
    if enabled is False and has_thinking_toggle and requested is not None:
        raise UpstreamError("AI_REASONING_UNSUPPORTED", 400)
    if requested is not None:
        if not supports_reasoning:
            raise UpstreamError("AI_REASONING_UNSUPPORTED", 400)
        if requested not in route.reasoning_efforts:
            raise UpstreamError("AI_REASONING_UNSUPPORTED", 400)
        body["reasoning_effort"] = requested
    elif enabled is True:
        if route.default_reasoning_effort:
            body["reasoning_effort"] = route.default_reasoning_effort
    elif enabled is False and has_thinking_toggle:
        pass
    elif supports_reasoning and route.default_reasoning_effort:
        body["reasoning_effort"] = route.default_reasoning_effort
    if isinstance(body.get("reasoning"), dict):
        reasoning = dict(body["reasoning"])
        reasoning.pop("effort", None)
        reasoning.pop("enabled", None)
        if reasoning:
            body["reasoning"] = reasoning
        else:
            body.pop("reasoning", None)
    _apply_thinking_toggle(body, route, enabled)
    body["model"] = route.upstream_model
    return body


def _image_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    head = value[:32].lower()
    if head.startswith(("http://", "https://", "data:image/")):
        return len(value) <= max(1024, ai_settings().ocr_max_image_bytes * 2)
    return False


def _content_chars(content: Any, *, allow_images: bool) -> tuple[int, int]:
    if isinstance(content, str):
        return len(content), 0
    if not isinstance(content, list):
        raise UpstreamError("AI_BAD_REQUEST", 400)
    chars = 0
    images = 0
    for part in content:
        if not isinstance(part, dict):
            raise UpstreamError("AI_BAD_REQUEST", 400)
        kind = part.get("type")
        if kind == "text":
            text = part.get("text")
            if not isinstance(text, str):
                raise UpstreamError("AI_BAD_REQUEST", 400)
            chars += len(text)
        elif kind == "image_url":
            if not allow_images:
                raise UpstreamError("AI_BAD_REQUEST", 400)
            image = part.get("image_url")
            if not isinstance(image, dict) or not _image_url(image.get("url")):
                raise UpstreamError("AI_BAD_REQUEST", 400)
            images += 1
        else:
            raise UpstreamError("AI_BAD_REQUEST", 400)
    return chars, images


def _validate_tool_message(message: dict[str, Any], *, allow_tools: bool) -> int:
    has_tool_call = "tool_calls" in message
    has_function_call = "function_call" in message
    if has_function_call:
        raise UpstreamError("AI_TOOLS_UNSUPPORTED", 400)
    if message.get("role") == "tool":
        if not allow_tools or not isinstance(message.get("tool_call_id"), str) or not message[
            "tool_call_id"
        ].strip():
            raise UpstreamError("AI_TOOLS_UNSUPPORTED", 400)
        return 0
    if "tool_call_id" in message:
        raise UpstreamError("AI_TOOLS_UNSUPPORTED", 400)
    if not has_tool_call:
        return 0
    if not allow_tools:
        raise UpstreamError("AI_TOOLS_UNSUPPORTED", 400)
    calls = message.get("tool_calls")
    if not isinstance(calls, list) or not calls:
        raise UpstreamError("AI_BAD_REQUEST", 400)
    chars = 0
    for call in calls:
        if not isinstance(call, dict):
            raise UpstreamError("AI_BAD_REQUEST", 400)
        function = call.get("function")
        if (
            not isinstance(call.get("id"), str)
            or not call["id"].strip()
            or call.get("type") != "function"
            or not isinstance(function, dict)
            or not isinstance(function.get("name"), str)
            or not function["name"].strip()
            or not isinstance(function.get("arguments"), str)
        ):
            raise UpstreamError("AI_BAD_REQUEST", 400)
        chars += len(call["id"]) + len(function["name"]) + len(function["arguments"])
    return chars


def validate_chat_payload(
    payload: Any, route: ModelRoute, *, allow_tools: bool = False
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise UpstreamError("AI_BAD_REQUEST", 400)
    settings = ai_settings()
    choice_count = payload.get("n", 1)
    if (
        isinstance(choice_count, bool)
        or not isinstance(choice_count, int)
        or choice_count != 1
    ):
        raise UpstreamError("AI_BAD_REQUEST", 400)
    tool_fields = {"tools", "tool_choice", "functions", "function_call", "parallel_tool_calls"}
    tool_chars = 0
    if tool_fields.intersection(payload):
        if not allow_tools or {"functions", "function_call"}.intersection(payload):
            raise UpstreamError("AI_TOOLS_UNSUPPORTED", 400)
        from app.services.coach_tools import valid_tool_payload

        if not valid_tool_payload(payload):
            raise UpstreamError("AI_TOOLS_UNSUPPORTED", 400)
        tool_chars = len(
            json.dumps(
                {key: payload[key] for key in tool_fields if key in payload},
                ensure_ascii=False,
                default=str,
            )
        )
        if tool_chars > settings.max_prompt_chars:
            raise UpstreamError("AI_MESSAGE_TOO_LARGE", 400)
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise UpstreamError("AI_BAD_REQUEST", 400)
    if len(messages) > settings.max_messages:
        raise UpstreamError("AI_MESSAGE_TOO_LARGE", 400)
    total_chars = tool_chars
    total_images = 0
    for message in messages:
        if not isinstance(message, dict):
            raise UpstreamError("AI_BAD_REQUEST", 400)
        role = message.get("role")
        if not isinstance(role, str) or role not in {"system", "user", "assistant", "tool"}:
            raise UpstreamError("AI_BAD_REQUEST", 400)
        total_chars += _validate_tool_message(message, allow_tools=allow_tools)
        reasoning = message.get("reasoning_content")
        if reasoning is not None:
            if not isinstance(reasoning, str):
                raise UpstreamError("AI_BAD_REQUEST", 400)
            total_chars += len(reasoning)
        content = message.get("content")
        if content is None:
            if role != "assistant" or not message.get("tool_calls"):
                raise UpstreamError("AI_BAD_REQUEST", 400)
            chars, images = 0, 0
        else:
            chars, images = _content_chars(
                content, allow_images=role in {"user", "assistant"}
            )
        if chars > settings.max_message_chars:
            raise UpstreamError("AI_MESSAGE_TOO_LARGE", 400)
        total_chars += chars
        total_images += images
    if total_chars > settings.max_prompt_chars:
        raise UpstreamError("AI_MESSAGE_TOO_LARGE", 400)
    if total_images > settings.max_image_parts:
        raise UpstreamError("AI_BAD_REQUEST", 400)

    requested: list[int] = []
    for key in ("max_tokens", "max_completion_tokens"):
        if key not in payload:
            continue
        value = payload[key]
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise UpstreamError("AI_MAX_TOKENS_INVALID", 400)
        requested.append(value)
    hard_cap = settings.max_output_cap
    if route.max_output_tokens is not None:
        hard_cap = min(hard_cap, int(route.max_output_tokens))
    if any(value > hard_cap for value in requested):
        raise UpstreamError("AI_MAX_TOKENS_INVALID", 400)
    prompt_tokens = reservation_prompt_tokens(payload)
    if route.context_window is not None:
        if any(value > int(route.context_window) for value in requested):
            raise UpstreamError("AI_MAX_TOKENS_INVALID", 400)
        if prompt_tokens >= int(route.context_window):
            raise UpstreamError("AI_CONTEXT_TOO_LARGE", 400)
    clean = dict(payload)
    if not requested:
        default = min(settings.max_output_default, hard_cap)
        if route.context_window is not None:
            default = min(default, int(route.context_window) - prompt_tokens)
        if default <= 0:
            raise UpstreamError("AI_CONTEXT_TOO_LARGE", 400)
        clean["max_tokens"] = default
    if route.context_window is not None:
        limit = min(int(route.context_window), hard_cap)
        for key in ("max_tokens", "max_completion_tokens"):
            if key in clean and prompt_tokens + int(clean[key]) > int(route.context_window):
                raise UpstreamError("AI_CONTEXT_TOO_LARGE", 400)
        if requested and max(requested) > limit:
            raise UpstreamError("AI_MAX_TOKENS_INVALID", 400)
    return clean


def _utf8_len(value: str) -> int:
    return len(value.encode("utf-8"))


def _tool_payload_chars(payload: dict[str, Any]) -> int:
    keys = ("tools", "tool_choice", "functions", "function_call", "parallel_tool_calls")
    if not any(key in payload for key in keys):
        return 0
    return _utf8_len(
        json.dumps(
            {key: payload[key] for key in keys if key in payload},
            ensure_ascii=False,
            default=str,
        )
    )


def reservation_prompt_tokens(payload: dict[str, Any]) -> int:
    settings = ai_settings()
    total = _tool_payload_chars(payload)
    images = 0
    for message in payload.get("messages") or []:
        if not isinstance(message, dict):
            continue
        total += 8
        role = message.get("role")
        if isinstance(role, str):
            total += _utf8_len(role)
        reasoning = message.get("reasoning_content")
        if isinstance(reasoning, str):
            total += _utf8_len(reasoning)
        calls = message.get("tool_calls")
        if isinstance(calls, list):
            total += _utf8_len(json.dumps(calls, ensure_ascii=False, default=str))
        content = message.get("content")
        if isinstance(content, str):
            total += _utf8_len(content)
        elif isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text" and isinstance(part.get("text"), str):
                    total += _utf8_len(part["text"])
                elif part.get("type") == "image_url":
                    images += 1
    return total + images * settings.image_token_budget


def payload_chars(payload: dict[str, Any]) -> tuple[int, int]:
    total = 0
    images = 0
    for message in payload.get("messages") or []:
        if not isinstance(message, dict):
            continue
        try:
            total += _validate_tool_message(message, allow_tools=True)
        except UpstreamError:
            pass
        reasoning = message.get("reasoning_content")
        if isinstance(reasoning, str):
            total += len(reasoning)
        try:
            chars, count = _content_chars(
                message.get("content"), allow_images=message.get("role") in {"user", "assistant"}
            )
        except UpstreamError:
            continue
        total += chars
        images += count
    return total, images


def estimate_reservation_tokens(payload: dict[str, Any]) -> int:
    value = payload.get("max_completion_tokens", payload.get("max_tokens"))
    output = value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0
    return reservation_prompt_tokens(payload) + output


async def validate_provider_configuration() -> None:
    async with SessionLocal() as db:
        rows = list((await db.scalars(select(AiProvider))).all())
    for row in rows:
        try:
            decrypt_key(row.key_encrypted)
        except ProviderKeyError as exc:
            raise RuntimeError("AI provider registry requires a valid AI_MASTER_KEY") from exc


async def upstream_configured() -> bool:
    async with SessionLocal() as db:
        total = int(await db.scalar(select(func.count()).select_from(AiProvider)) or 0)
        rows = (
            list(
                (
                    await db.scalars(
                        select(AiProvider).where(AiProvider.enabled.is_(True))
                    )
                ).all()
            )
            if total
            else []
        )
    if total:
        return any(_candidate_from_row(row) is not None for row in rows)
    settings = ai_settings()
    return bool(settings.upstream_api_key and settings.upstream_base_url.strip())


async def provider_counts() -> tuple[int, int]:
    async with SessionLocal() as db:
        total = int(await db.scalar(select(func.count()).select_from(AiProvider)) or 0)
        enabled = int(
            await db.scalar(
                select(func.count()).select_from(AiProvider).where(AiProvider.enabled.is_(True))
            )
            or 0
        )
        if total == 0 and ai_settings().upstream_api_key and ai_settings().upstream_base_url.strip():
            enabled = 1
        return total, enabled


async def _record(
    provider_id: int | None,
    *,
    used_at: datetime,
    ok: bool,
    error_code: str | None = None,
) -> None:
    if provider_id is None:
        return
    async with SessionLocal() as db:
        row = await db.get(AiProvider, provider_id)
        if row is None:
            return
        row.last_used_at = used_at
        if ok:
            row.last_ok_at = used_at
        else:
            row.last_error_code = error_code
            row.last_error_at = used_at
        await db.commit()


async def chat_completion(
    payload: dict[str, Any], *, invocation: Any = None
) -> dict[str, Any]:
    route = invocation.route if invocation is not None else await _resolve_model_route(
        str(payload.get("model") or "").strip()
    )
    source = invocation.payload if invocation is not None and invocation.payload is not None else payload
    body = _apply_route(source, route)
    if not route.candidates:
        raise UpstreamError("AI_NO_PROVIDER", 503)
    last_error: UpstreamError | None = None
    for candidate in route.candidates:
        used_at = datetime.now(timezone.utc)
        try:
            async with _client(candidate) as client:
                response = await client.post("/chat/completions", json=body)
            if response.status_code != 200:
                raise _translate_http(response.status_code)
            if len(response.content) > ai_settings().max_response_bytes:
                raise UpstreamError("AI_UPSTREAM_ERROR", 502)
            result = response.json()
            if not isinstance(result, dict):
                raise UpstreamError("AI_UPSTREAM_ERROR", 502)
        except Exception as exc:
            error = exc if isinstance(exc, UpstreamError) else _translate_exception(exc)
            await _record(candidate.id, used_at=used_at, ok=False, error_code=error.code)
            if error.code not in RETRYABLE_CODES:
                raise error
            last_error = error
            continue
        if invocation is not None:
            invocation.executed_provider_id = candidate.id
            invocation.executed_provider_name = candidate.name
            invocation.observe(
                tokens=usage.token_fields(result.get("usage")),
                prompt_chars=usage.prompt_chars(source),
                completion_chars=len(usage.answer_text(result)),
                has_output=usage.has_message_output(result),
            )
        await _record(candidate.id, used_at=used_at, ok=True)
        return result
    raise last_error or UpstreamError("AI_NO_PROVIDER", 503)


async def chat_completion_stream(
    payload: dict[str, Any], meta: dict[str, Any], *, invocation: Any = None
) -> AsyncGenerator[bytes, None]:
    route = invocation.route if invocation is not None else await _resolve_model_route(
        str(payload.get("model") or "").strip()
    )
    source = invocation.payload if invocation is not None and invocation.payload is not None else payload
    body = _apply_route(source, route)
    body["stream"] = True
    options = dict(body.get("stream_options") or {})
    options["include_usage"] = True
    body["stream_options"] = options
    if not route.candidates:
        raise UpstreamError("AI_NO_PROVIDER", 503)

    last_error: UpstreamError | None = None
    selected: ProviderCandidate | None = None
    client: httpx.AsyncClient | None = None
    stream_context = None
    response: httpx.Response | None = None
    used_at = datetime.now(timezone.utc)
    for candidate in route.candidates:
        used_at = datetime.now(timezone.utc)
        client = _client(candidate)
        stream_context = client.stream("POST", "/chat/completions", json=body)
        try:
            response = await stream_context.__aenter__()
            if response.status_code != 200:
                meta["error_body"] = (await response.aread())[:2048]
                raise _translate_http(response.status_code)
        except Exception as exc:
            error = exc if isinstance(exc, UpstreamError) else _translate_exception(exc)
            await _record(candidate.id, used_at=used_at, ok=False, error_code=error.code)
            if response is not None:
                await stream_context.__aexit__(None, None, None)
            await client.aclose()
            client = None
            response = None
            if error.code not in RETRYABLE_CODES:
                raise error
            last_error = error
            continue
        selected = candidate
        if invocation is not None:
            invocation.executed_provider_id = candidate.id
            invocation.executed_provider_name = candidate.name
        break

    if selected is None or client is None or response is None:
        raise last_error or UpstreamError("AI_NO_PROVIDER", 503)

    meta["status_code"] = response.status_code
    meta["content_type"] = response.headers.get("content-type", "")
    await _record(selected.id, used_at=used_at, ok=True)

    async def _generate() -> AsyncGenerator[bytes, None]:
        try:
            async for chunk in response.aiter_bytes():
                yield chunk
        except Exception as exc:
            error = _translate_exception(exc)
            await _record(selected.id, used_at=datetime.now(timezone.utc), ok=False, error_code=error.code)
            raise error from None
        finally:
            await stream_context.__aexit__(None, None, None)
            await client.aclose()

    async for piece in _generate():
        yield piece


def _discovery_int(entry: dict[str, Any], *keys: str) -> int | None:
    for key in keys:
        value = entry.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, int) and value > 0:
            return value
        if isinstance(value, float) and value > 0 and value.is_integer():
            return int(value)
    return None


_EFFORT_LIST_KEYS = (
    "reasoning_efforts",
    "reasoningEfforts",
    "thinking_efforts",
    "thinkingEfforts",
    "thinking_levels",
    "thinkingLevels",
    "reasoning_levels",
    "reasoningLevels",
)
_NESTED_EFFORT_PATHS = (
    ("reasoning", "efforts"),
    ("reasoning", "levels"),
    ("reasoning", "reasoning_efforts"),
    ("reasoning", "supported_efforts"),
    ("thinking", "efforts"),
    ("thinking", "levels"),
    ("thinking", "thinking_efforts"),
    ("thinking", "thinking_levels"),
)
_DEFAULT_EFFORT_KEYS = (
    "default_reasoning_effort",
    "defaultReasoningEffort",
    "default_thinking_effort",
    "defaultThinkingEffort",
    "default_thinking_level",
    "defaultThinkingLevel",
)
_NESTED_DEFAULT_EFFORT_PATHS = (
    ("reasoning", "default"),
    ("reasoning", "default_effort"),
    ("reasoning", "defaultEffort"),
    ("thinking", "default"),
    ("thinking", "default_level"),
    ("thinking", "defaultLevel"),
)
_SCHEMA_CONTAINER_KEYS = (
    "schema",
    "input_schema",
    "inputSchema",
    "parameter_schema",
    "parameterSchema",
    "parameters",
    "json_schema",
    "jsonSchema",
)
_FULL_EFFORT_FIELD_NAMES = frozenset(
    {
        "reasoningeffort",
        "reasoningefforts",
        "reasoninglevel",
        "reasoninglevels",
        "thinkingeffort",
        "thinkingefforts",
        "thinkinglevel",
        "thinkinglevels",
    }
)
_GENERIC_EFFORT_FIELD_NAMES = frozenset({"effort", "efforts", "level", "levels"})
_EFFORT_NAMESPACE_KEYS = frozenset({"reasoning", "thinking"})
_REASONING_PARAMETER_NAMES = frozenset(
    {
        "reasoning",
        "reasoningeffort",
        "reasoningefforts",
        "thinking",
        "thinkingeffort",
        "thinkingefforts",
        "thinkinglevel",
        "thinkinglevels",
    }
)


def _normalize_field_name(value: str) -> str:
    return value.strip().lower().replace("_", "").replace("-", "").replace(".", "")


def _discovery_capabilities(entry: dict[str, Any]) -> list[str]:
    allowed = ("text", "vision", "reasoning", "thinking_toggle")
    result: list[str] = []
    raw = entry.get("capabilities")
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str) and item.lower() in allowed and item.lower() not in result:
                result.append(item.lower())
    for flag, capability in (
        ("supports_text", "text"),
        ("supports_vision", "vision"),
        ("supports_reasoning", "reasoning"),
    ):
        if entry.get(flag) is True and capability not in result:
            result.append(capability)
    for key in ("supported_parameters", "supportedParameters"):
        raw = entry.get(key)
        if not isinstance(raw, list):
            continue
        for item in raw:
            if (
                isinstance(item, str)
                and _normalize_field_name(item) in _REASONING_PARAMETER_NAMES
                and "reasoning" not in result
            ):
                result.append("reasoning")
    return result


def _clean_effort_values(raw: Any) -> list[str] | None:
    if not isinstance(raw, list):
        return None
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        value = item.strip()
        if value and len(value) <= 32 and value not in cleaned:
            cleaned.append(value)
    if raw and not cleaned:
        return None
    return cleaned


def _nested_dict_value(entry: dict[str, Any], path: tuple[str, ...]) -> Any:
    node: Any = entry
    for key in path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _schema_efforts(
    node: Any, depth: int = 0, in_effort_namespace: bool = False
) -> list[str] | None:
    if depth > 6:
        return None
    if isinstance(node, dict):
        for key, value in node.items():
            normalized = _normalize_field_name(key)
            if normalized in _EFFORT_NAMESPACE_KEYS and isinstance(value, (dict, list)):
                found = _schema_efforts(value, depth + 1, True)
                if found:
                    return found
                continue
            if isinstance(value, dict):
                recognized = normalized in _FULL_EFFORT_FIELD_NAMES or (
                    in_effort_namespace and normalized in _GENERIC_EFFORT_FIELD_NAMES
                )
                if recognized:
                    cleaned = _clean_effort_values(value.get("enum"))
                    if cleaned:
                        return cleaned
            found = _schema_efforts(value, depth + 1, in_effort_namespace)
            if found:
                return found
    elif isinstance(node, list):
        for item in node:
            found = _schema_efforts(item, depth + 1, in_effort_namespace)
            if found:
                return found
    return None


def _discovery_efforts(entry: dict[str, Any]) -> tuple[list[str], bool]:
    for key in _EFFORT_LIST_KEYS:
        cleaned = _clean_effort_values(entry.get(key))
        if cleaned is not None:
            return cleaned, True
    for path in _NESTED_EFFORT_PATHS:
        cleaned = _clean_effort_values(_nested_dict_value(entry, path))
        if cleaned is not None:
            return cleaned, True
    for key in _SCHEMA_CONTAINER_KEYS:
        container = entry.get(key)
        if isinstance(container, (dict, list)):
            cleaned = _schema_efforts(container)
            if cleaned is not None:
                return cleaned, True
    return [], False


def _discovery_default_effort(entry: dict[str, Any], efforts: list[str]) -> str | None:
    if not efforts:
        return None
    candidates = [entry.get(key) for key in _DEFAULT_EFFORT_KEYS]
    candidates.extend(_nested_dict_value(entry, path) for path in _NESTED_DEFAULT_EFFORT_PATHS)
    for value in candidates:
        if isinstance(value, str):
            candidate = value.strip()
            if candidate and candidate in efforts:
                return candidate
    return None


def _discovery_rate(entry: dict[str, Any]) -> float | None:
    value = entry.get("rate")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return float(value)


def _parse_discovery_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        for key in ("data", "models"):
            if isinstance(payload.get(key), list):
                rows = payload[key]
                break
        else:
            rows = []
    else:
        rows = []
    items: list[dict[str, Any]] = []
    for entry in rows:
        if not isinstance(entry, dict):
            continue
        upstream = entry.get("id") or entry.get("model")
        if not isinstance(upstream, str) or not upstream.strip():
            continue
        display = entry.get("display_name") or entry.get("displayName")
        name = display.strip() if isinstance(display, str) and display.strip() else None
        efforts, efforts_known = _discovery_efforts(entry)
        capabilities = _discovery_capabilities(entry)
        if efforts and "reasoning" not in capabilities:
            capabilities.append("reasoning")
        items.append(
            {
                "upstreamName": upstream.strip(),
                "name": name,
                "contextWindow": _discovery_int(
                    entry, "context_window", "context_length", "max_context_length"
                ),
                "maxOutputTokens": _discovery_int(
                    entry, "max_output_tokens", "max_completion_tokens"
                ),
                "capabilities": capabilities,
                "reasoningEfforts": efforts,
                "reasoningEffortsKnown": efforts_known,
                "defaultReasoningEffort": _discovery_default_effort(entry, efforts),
                "rate": _discovery_rate(entry),
            }
        )
        if len(items) >= DISCOVERY_MAX_ITEMS:
            break
    return items


async def discover_models(provider: AiProvider) -> list[dict[str, Any]]:
    """Read GET {base_url}/models and return only metadata the upstream actually exposes."""
    candidate = _candidate_from_row(provider)
    if candidate is None:
        raise UpstreamError("AI_MODEL_NOT_BOUND", 503)
    used_at = datetime.now(timezone.utc)
    try:
        async with _discovery_client(candidate) as client:
            async with client.stream("GET", "/models") as response:
                if response.status_code != 200:
                    raise _translate_http(response.status_code)
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > DISCOVERY_MAX_BYTES:
                        raise UpstreamError("AI_UPSTREAM_ERROR", 502)
        payload = json.loads(bytes(raw).decode("utf-8"))
        items = _parse_discovery_payload(payload)
    except UpstreamError as exc:
        await _record(provider.id, used_at=used_at, ok=False, error_code=exc.code)
        raise
    except Exception as exc:
        error = exc if isinstance(exc, UpstreamError) else _translate_exception(exc)
        await _record(provider.id, used_at=used_at, ok=False, error_code=error.code)
        raise error from None
    await _record(provider.id, used_at=used_at, ok=True)
    return items


async def test_provider(provider: AiProvider) -> dict[str, Any]:
    started = time.monotonic()
    used_at = datetime.now(timezone.utc)
    try:
        candidate = ProviderCandidate(
            id=provider.id,
            base_url=provider.base_url,
            api_key=decrypt_key(provider.key_encrypted),
        )
        async with _client(candidate) as client:
            response = await client.get("/models")
        if response.status_code != 200:
            raise _translate_http(response.status_code)
        error = None
    except Exception as exc:
        error = exc if isinstance(exc, UpstreamError) else _translate_exception(exc)
    latency_ms = max(0, int((time.monotonic() - started) * 1000))
    await _record(
        provider.id,
        used_at=used_at,
        ok=error is None,
        error_code=error.code if error else None,
    )
    return {
        "ok": error is None,
        "latencyMs": latency_ms,
        "errorCode": error.code if error else None,
    }
