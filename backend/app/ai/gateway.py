from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, AsyncGenerator

from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.types import Receive, Scope, Send

from app.ai import billing, providers, quota, registry, usage
from app.ai.config import ai_settings
from app.ai.providers import UpstreamError
from app.db.engine import SessionLocal

_logger = logging.getLogger(__name__)

DONE_FRAME = b"data: [DONE]\n\n"
_slots: PrioritySlots | None = None


@dataclass
class Principal:
    user_id: int
    role: str
    api_key_id: int | None = None
    plan: str = "free"

    @property
    def limiter_key(self) -> str:
        return f"k:{self.api_key_id}" if self.api_key_id else f"u:{self.user_id}"


class PrioritySlots:
    def __init__(self, limit: int) -> None:
        self._limit = max(1, int(limit))
        self._used = 0
        self._seq = 0
        self._waiters: list[tuple[int, int, asyncio.Future[None]]] = []

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def in_use(self) -> int:
        return self._used

    @property
    def waiting(self) -> int:
        return len(self._waiters)

    def _enqueue(self, priority: int) -> tuple[int, int, asyncio.Future[None]]:
        self._seq += 1
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        entry = (int(priority), self._seq, future)
        self._waiters.append(entry)
        self._waiters.sort(key=lambda item: (-item[0], item[1]))
        return entry

    async def acquire(self, priority: int) -> None:
        if self._used < self._limit and not self._waiters:
            self._used += 1
            return
        entry = self._enqueue(priority)
        try:
            await entry[2]
        except asyncio.CancelledError:
            if entry in self._waiters:
                self._waiters.remove(entry)
            elif not entry[2].cancelled():
                self.release()
            raise

    def release(self) -> None:
        while self._waiters:
            _, _, future = self._waiters.pop(0)
            if future.done():
                continue
            future.set_result(None)
            return
        if self._used > 0:
            self._used -= 1


class GatewayError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400, detail: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.detail = detail or {}


def _get_slots() -> PrioritySlots:
    global _slots
    if _slots is None:
        _slots = PrioritySlots(ai_settings().max_concurrency)
    return _slots


def error_response(exc: GatewayError | UpstreamError, request_id: str) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {"code": exc.code, "message": exc.message, "request_id": request_id}
    }
    detail = getattr(exc, "detail", None)
    if detail:
        body["error"]["detail"] = detail
    return JSONResponse(body, status_code=exc.status_code)


def quota_response(exc: quota.QuotaError, request_id: str) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {
            "code": exc.code,
            "message": exc.message,
            "request_id": request_id,
            "detail": exc.detail,
        }
    }
    return JSONResponse(body, status_code=exc.status_code)


def sse_data_frame(payload: dict[str, Any]) -> bytes:
    return b"data: " + json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n\n"


def sse_error_frame(code: str, message: str) -> bytes:
    return sse_data_frame({"error": {"code": code, "message": message}})


def _looks_like_sse(chunk: bytes) -> bool:
    head = bytes(chunk or b"")[:16].decode("utf-8", "replace").lstrip().lower()
    if not head:
        return True
    return head.startswith(("data:", ":", "event:", "id:", "retry:"))


async def _validate_payload(
    db: AsyncSession, payload: Any, *, allow_tools: bool = False, plan: str | None = None
) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise GatewayError("AI_BAD_REQUEST", "body must be a JSON object")
    tool_fields = {"tools", "tool_choice", "functions", "function_call", "parallel_tool_calls"}
    if tool_fields.intersection(payload):
        if not allow_tools or {"functions", "function_call"}.intersection(payload):
            raise GatewayError("AI_TOOLS_UNSUPPORTED", "tool calling is restricted to Coach")
        from app.services.coach_tools import valid_tool_payload

        if not valid_tool_payload(payload):
            raise GatewayError("AI_TOOLS_UNSUPPORTED", "tools must match the Coach allowlist")
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise GatewayError("AI_BAD_REQUEST", "messages must be a non-empty list")
    if not allow_tools and any(
        isinstance(message, dict) and (
            message.get("role") in {"tool", "function"}
            or "tool_calls" in message or "function_call" in message
        ) for message in messages
    ):
        raise GatewayError("AI_TOOLS_UNSUPPORTED", "tool messages are restricted to Coach")
    requested = payload.get("model")
    if requested is None or (isinstance(requested, str) and not requested.strip()):
        model = await registry.resolve_default_model(db, plan=plan)
        if not model:
            raise GatewayError(
                "AI_NO_MODEL_CONFIGURED", "no enabled AI model is configured", 503
            )
    elif isinstance(requested, str):
        model = requested.strip()
    else:
        raise GatewayError("AI_BAD_REQUEST", "model must be a string")
    if not await registry.model_allowed(db, model):
        raise GatewayError("AI_MODEL_NOT_ALLOWED", "model is not in the allowlist")
    clean = dict(payload)
    clean["model"] = model
    return clean


async def _blocking_with_billing(
    db: AsyncSession,
    principal: Principal,
    payload: dict[str, Any],
    request_id: str,
    started: float,
    invocation: billing.Invocation,
) -> JSONResponse:
    try:
        try:
            body = await providers.chat_completion(payload, invocation=invocation)
        except UpstreamError as exc:
            await billing.settle(
                db,
                principal,
                request_id,
                model=payload["model"],
                status="error",
                error_code=exc.code,
                started=started,
                prompt_chars=usage.prompt_chars(payload),
                invocation=invocation,
            )
            return error_response(exc, request_id)
        tokens = usage.token_fields(body.get("usage"))
        await billing.settle(
            db,
            principal,
            request_id,
            model=payload["model"],
            status="success",
            started=started,
            tokens=tokens,
            prompt_chars=usage.prompt_chars(payload),
            completion_chars=len(usage.answer_text(body)),
            has_output=usage.has_message_output(body),
            invocation=invocation,
        )
        return JSONResponse(body)
    except asyncio.CancelledError:
        await billing.finish(db, invocation, status="cancelled", error_code="CancelledError")
        raise
    except Exception as exc:
        await billing.finish(
            db, invocation, status="error", error_code=type(exc).__name__
        )
        raise


_settle_tasks: set[asyncio.Task[None]] = set()
_settle_failure_count = 0


async def _settle_in_own_session(
    principal: Principal,
    request_id: str,
    *,
    invocation: billing.Invocation | None = None,
    **fields: Any,
) -> None:
    async with SessionLocal() as db:
        await billing.settle(
            db,
            principal,
            request_id,
            invocation=invocation,
            **fields,
        )


def _settle_done(task: asyncio.Task[None]) -> None:
    global _settle_failure_count
    _settle_tasks.discard(task)
    if task.cancelled():
        _settle_failure_count += 1
        _logger.error("ai settle task cancelled: %s", task.get_name())
        return
    exc = task.exception()
    if exc is not None:
        _settle_failure_count += 1
        _logger.error(
            "ai settle task failed: %s (%s)", task.get_name(), type(exc).__name__, exc_info=exc
        )


def _spawn_settle(
    principal: Principal,
    request_id: str,
    *,
    invocation: billing.Invocation | None = None,
    **fields: Any,
) -> asyncio.Task[None]:
    task = asyncio.create_task(
        _settle_in_own_session(principal, request_id, invocation=invocation, **fields),
        name=f"ai-settle:{request_id}",
    )
    _settle_tasks.add(task)
    task.add_done_callback(_settle_done)
    return task


def pending_settles() -> int:
    return sum(1 for task in _settle_tasks if not task.done())


def settle_failures() -> int:
    return _settle_failure_count


async def drain_settles(timeout: float | None = None) -> bool:
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        pending = [task for task in _settle_tasks if not task.done()]
        if not pending:
            return True
        if deadline is None:
            await asyncio.sleep(0.01)
            continue
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            _logger.warning("ai settle drain timed out: %s task(s) still running", len(pending))
            return False
        await asyncio.sleep(min(0.05, remaining))


class _SettledStream:
    def __init__(
        self,
        source: AsyncGenerator[bytes, None],
        finish: Callable[[], asyncio.Task[None]],
        cancel: Callable[[], None],
    ) -> None:
        self._source = source
        self._finish = finish
        self._cancel = cancel
        self._finished = False
        self._cancelled = False
        self._task: asyncio.Task[None] | None = None

    def __aiter__(self) -> _SettledStream:
        return self

    def _finish_once(self) -> asyncio.Task[None] | None:
        if self._finished:
            return None
        self._finished = True
        self._task = self._finish()
        return self._task

    def _cancel_once(self) -> None:
        if not self._cancelled and not self._finished:
            self._cancelled = True
            self._cancel()

    async def __anext__(self) -> bytes:
        try:
            return await self._source.__anext__()
        except StopAsyncIteration:
            task = self._finish_once()
            if task is not None:
                await asyncio.wait({task})
            raise
        except BaseException:
            self._cancel_once()
            self._finish_once()
            raise

    async def aclose(self) -> None:
        self._cancel_once()
        self._finish_once()
        try:
            await self._source.aclose()
        except Exception:
            pass


class _SettledResponse(StreamingResponse):
    def __init__(self, stream: _SettledStream, **kwargs: Any) -> None:
        super().__init__(stream, **kwargs)
        self._settled = stream

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._settled.aclose()


async def handle_chat(
    db: AsyncSession, principal: Principal, payload: Any, request_id: str,
    *, allow_tools: bool = False,
) -> Response:
    started = time.monotonic()
    try:
        clean = await _validate_payload(
            db, payload, allow_tools=allow_tools, plan=principal.plan
        )
    except GatewayError as exc:
        return error_response(exc, request_id)
    required_plan = await registry.model_min_plan(db, clean["model"])
    if required_plan is not None and quota.PLAN_RANK.get(
        principal.plan, 0
    ) < quota.PLAN_RANK.get(required_plan, 0):
        return error_response(
            GatewayError("plan_required", "model requires a higher plan", 403), request_id
        )
    if not await billing.rate_limited(
        principal.limiter_key, multiplier=ai_settings().rate_multiplier_for(principal.plan)
    ):
        return error_response(
            GatewayError("AI_RATE_LIMITED", "too many requests", 429), request_id
        )
    try:
        allowed, used, limit = await quota.peek(db, principal.user_id, principal.plan)
    except Exception as exc:
        _logger.warning("ai quota peek failed: %s", type(exc).__name__)
        return error_response(
            GatewayError("AI_QUOTA_UNAVAILABLE", "quota check unavailable", 503), request_id
        )
    if not allowed:
        return error_response(
            GatewayError(
                "AI_QUOTA_EXCEEDED",
                "monthly quota exceeded",
                429,
                {"used": used, "limit": limit},
            ),
            request_id,
        )

    blocking_payload = {
        key: value for key, value in clean.items() if key not in ("stream", "stream_options")
    }
    try:
        invocation = await billing.prepare(
            db,
            principal,
            request_id,
            payload=clean,
            endpoint="chat",
            allow_tools=allow_tools,
            started=started,
        )
    except quota.QuotaError as exc:
        return quota_response(exc, request_id)
    except UpstreamError as exc:
        return error_response(exc, request_id)

    model = invocation.model
    estimated_prompt_chars = usage.prompt_chars(invocation.payload)

    if not clean.get("stream"):
        return await _blocking_with_billing(
            db, principal, blocking_payload, request_id, started, invocation
        )

    meta: dict[str, Any] = {}
    stream_iter = providers.chat_completion_stream(
        clean, meta, invocation=invocation
    )
    first: bytes | None = None
    try:
        first = await stream_iter.__anext__()
    except StopAsyncIteration:
        first = b""
        stream_iter = None
    except UpstreamError as exc:
        rejection = str(meta.get("error_body") or b"").lower()
        unsupported = exc.code == "AI_TOOLS_UNSUPPORTED" or (
            clean.get("tools") and "tool" in rejection and any(
                marker in rejection for marker in ("not support", "unsupported", "not allowed", "unknown parameter", "unrecognized")
            )
        )
        if clean.get("tools") and unsupported:
            exc = UpstreamError("AI_TOOLS_UNSUPPORTED", 400)
            await billing.settle(
                db, principal, request_id, model=model, status="error", error_code=exc.code,
                started=started, prompt_chars=estimated_prompt_chars, invocation=invocation,
            )
            return error_response(exc, request_id)
        try:
            response = await _blocking_with_billing(
                db, principal, blocking_payload, request_id, started, invocation
            )
        except UpstreamError as fallback_exc:
            await billing.settle(
                db,
                principal,
                request_id,
                model=model,
                status="error",
                error_code=fallback_exc.code,
                started=started,
                prompt_chars=estimated_prompt_chars,
                invocation=invocation,
            )
            return error_response(fallback_exc, request_id)
        return _wrap_json_as_sse(response, request_id)
    except BaseException as exc:
        try:
            await billing.settle(
                db,
                principal,
                request_id,
                model=model,
                status="cancelled",
                error_code=type(exc).__name__,
                started=started,
                prompt_chars=estimated_prompt_chars,
                invocation=invocation,
            )
        finally:
            try:
                await stream_iter.aclose()
            except Exception:
                pass
        raise

    content_type = str(meta.get("content_type") or "").lower()
    if "text/event-stream" in content_type:
        json_body = False
    elif content_type:
        json_body = "text/event-stream" not in content_type
    else:
        json_body = not _looks_like_sse(first)

    tracker = usage.StreamUsageTracker()
    state: dict[str, Any] = {
        "status": "success",
        "error_code": None,
        "first_token_ms": int((time.monotonic() - started) * 1000) if first else None,
        "json_result": None,
        "cancelled": False,
        "has_output": False,
    }

    async def _upstream_chunks() -> AsyncGenerator[bytes, None]:
        if first:
            yield first
        if stream_iter is None:
            return
        async for piece in stream_iter:
            yield piece

    def _finish() -> asyncio.Task[None]:
        tracker.close()
        invocation.release_slot()
        if json_body:
            result = state["json_result"] or {}
            tokens = usage.token_fields(result.get("usage"))
            completion_chars = len(usage.answer_text(result))
            output = state["has_output"] or usage.has_message_output(result)
        else:
            tokens = tracker.fields
            completion_chars = tracker.content_chars
            output = state["has_output"] or tracker.has_output
        return _spawn_settle(
            principal,
            request_id,
            invocation=invocation,
            model=model,
            status=state["status"],
            error_code=state["error_code"],
            started=started,
            first_token_ms=state["first_token_ms"],
            tokens=tokens,
            prompt_chars=estimated_prompt_chars,
            completion_chars=completion_chars,
            has_output=bool(output),
        )

    def _cancel() -> None:
        state["cancelled"] = True
        if state["status"] == "success":
            state["status"] = "cancelled"

    async def generate() -> AsyncGenerator[bytes, None]:
        settings = ai_settings()
        try:
            if json_body:
                raw = bytearray(first or b"")
                if len(raw) > settings.max_response_bytes:
                    raise UpstreamError("AI_UPSTREAM_ERROR", 502)
                if stream_iter is not None:
                    async for piece in stream_iter:
                        raw.extend(piece)
                        if len(raw) > settings.max_response_bytes:
                            raise UpstreamError("AI_UPSTREAM_ERROR", 502)
                parsed = json.loads(bytes(raw).decode("utf-8", "replace"))
                if not isinstance(parsed, dict):
                    raise UpstreamError("AI_UPSTREAM_ERROR", 502)
                state["json_result"] = parsed
                state["has_output"] = usage.has_message_output(parsed)
                yield sse_data_frame(parsed)
                yield DONE_FRAME
            else:
                async for chunk in _upstream_chunks():
                    tracker.feed(chunk)
                    if tracker.content_chars > settings.max_response_chars:
                        raise UpstreamError("AI_UPSTREAM_ERROR", 502)
                    if chunk:
                        state["has_output"] = tracker.has_output
                    if state["first_token_ms"] is None and chunk:
                        state["first_token_ms"] = int((time.monotonic() - started) * 1000)
                    yield chunk
                yield DONE_FRAME
        except Exception as exc:
            code = exc.code if isinstance(exc, UpstreamError) else "AI_UPSTREAM_ERROR"
            state["status"] = "error"
            state["error_code"] = code
            _logger.warning("ai stream failed: %s (%s)", type(exc).__name__, code)
            yield sse_error_frame(code, "stream interrupted")
            yield DONE_FRAME
        finally:
            if stream_iter is not None:
                try:
                    await stream_iter.aclose()
                except Exception:
                    pass

    return _SettledResponse(
        _SettledStream(generate(), _finish, _cancel),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-AI-Request-Id": request_id,
        },
    )


def _wrap_json_as_sse(response: JSONResponse, request_id: str) -> Response:
    if response.status_code != 200:
        return response

    async def _body() -> AsyncGenerator[bytes, None]:
        yield sse_data_frame(json.loads(response.body))
        yield DONE_FRAME

    return StreamingResponse(
        _body(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "X-AI-Request-Id": request_id,
        },
    )
