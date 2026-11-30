from __future__ import annotations

import json
import math
from typing import Any

CHARS_PER_TOKEN = 4
MAX_BUFFER_BYTES = 64 * 1024

_FRAME_SEPARATORS = (b"\r\n\r\n", b"\n\n")
_CORE_TOKEN_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")


def _to_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _cache_tokens(usage: dict[str, Any]) -> tuple[int | None, int | None]:
    details = usage.get("prompt_tokens_details")
    if not isinstance(details, dict):
        details = {}
    creation = usage.get("cache_creation")
    if not isinstance(creation, dict):
        creation = {}

    read = _to_int(details.get("cached_tokens"))
    if read is None:
        read = _to_int(usage.get("cache_read_input_tokens"))
    if read is None:
        read = _to_int(usage.get("prompt_cache_hit_tokens"))

    write = _to_int(details.get("cache_write_tokens"))
    if write is None:
        write = _to_int(usage.get("cache_creation_input_tokens"))
    if write is None:
        short = _to_int(creation.get("ephemeral_5m_input_tokens"))
        long = _to_int(creation.get("ephemeral_1h_input_tokens"))
        if short is not None and long is not None:
            write = short + long
        elif short is not None:
            write = short
        elif long is not None:
            write = long
    return read, write


def token_fields(usage: Any) -> dict[str, int | None]:
    fields: dict[str, int | None] = {
        "prompt_tokens": None,
        "completion_tokens": None,
        "total_tokens": None,
        "cache_read_tokens": None,
        "cache_write_tokens": None,
    }
    if not isinstance(usage, dict):
        return fields
    read, write = _cache_tokens(usage)
    fields["cache_read_tokens"] = read
    fields["cache_write_tokens"] = write

    prompt_tokens = _to_int(usage.get("prompt_tokens"))
    if prompt_tokens is None:
        base = _to_int(usage.get("input_tokens"))
        if base is not None:
            prompt_tokens = base + (read or 0) + (write or 0)
    fields["prompt_tokens"] = prompt_tokens
    completion_tokens = _to_int(usage.get("completion_tokens"))
    if completion_tokens is None:
        completion_tokens = _to_int(usage.get("output_tokens"))
    fields["completion_tokens"] = completion_tokens
    fields["total_tokens"] = _to_int(usage.get("total_tokens"))
    return fields


def has_tokens(fields: dict[str, int | None]) -> bool:
    return any(fields.get(key) is not None for key in _CORE_TOKEN_KEYS)


def _clean_rate(rate: object) -> float:
    if isinstance(rate, bool) or not isinstance(rate, (int, float)):
        return 1.0
    value = float(rate)
    if not math.isfinite(value) or value <= 0:
        return 1.0
    return value


def credit_units(total_tokens: int | None, rate: float = 1.0) -> int:
    total = max(0, int(total_tokens or 0))
    return max(1, math.ceil(round(total / 1000 * _clean_rate(rate), 9)))


def estimate_tokens_from_chars(prompt_chars: int, completion_chars: int) -> int:
    chars = max(0, int(prompt_chars)) + max(0, int(completion_chars))
    return math.ceil(chars / CHARS_PER_TOKEN)


def estimate_units(prompt_chars: int, completion_chars: int, rate: float = 1.0) -> int:
    return credit_units(estimate_tokens_from_chars(prompt_chars, completion_chars), rate)


def prompt_chars(payload: Any) -> int:
    if not isinstance(payload, dict):
        return 0
    try:
        return len(json.dumps(payload.get("messages") or [], ensure_ascii=False))
    except (TypeError, ValueError):
        return 0


def answer_text(body: Any) -> str:
    if not isinstance(body, dict):
        return ""
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0] if isinstance(choices[0], dict) else {}
    message = first.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    return content if isinstance(content, str) else ""


def _frame_payload(frame: str) -> dict[str, Any] | None:
    data = frame.strip()
    if not data.startswith("data:"):
        return None
    data = data[len("data:") :].strip()
    if not data or data == "[DONE]":
        return None
    try:
        payload = json.loads(data)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def _delta_chars(payload: dict[str, Any]) -> int:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return 0
    first = choices[0] if isinstance(choices[0], dict) else {}
    delta = first.get("delta")
    if not isinstance(delta, dict):
        return 0
    total = 0
    for name in ("content", "reasoning_content"):
        value = delta.get(name)
        if isinstance(value, str):
            total += len(value)
    return total


def _has_delta_output(payload: dict[str, Any]) -> bool:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return False
    first = choices[0] if isinstance(choices[0], dict) else {}
    delta = first.get("delta")
    if not isinstance(delta, dict):
        return False
    for name in ("content", "reasoning_content"):
        if isinstance(delta.get(name), str) and delta[name]:
            return True
    for name in ("tool_calls", "function_call"):
        value = delta.get(name)
        if isinstance(value, list) and value:
            return True
        if isinstance(value, dict) and value:
            return True
    return False


def has_message_output(body: Any) -> bool:
    if not isinstance(body, dict):
        return False
    if answer_text(body):
        return True
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        return False
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        return False
    tool_calls = message.get("tool_calls")
    if isinstance(tool_calls, list) and tool_calls:
        return True
    function_call = message.get("function_call")
    return isinstance(function_call, dict) and bool(function_call)


class StreamUsageTracker:
    def __init__(self) -> None:
        self._buffer = bytearray()
        self._content_chars = 0
        self._has_output = False
        self._fields: dict[str, int | None] = {
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
            "cache_read_tokens": None,
            "cache_write_tokens": None,
        }

    @property
    def fields(self) -> dict[str, int | None]:
        return dict(self._fields)

    @property
    def captured(self) -> bool:
        return has_tokens(self._fields)

    @property
    def content_chars(self) -> int:
        return self._content_chars

    @property
    def has_output(self) -> bool:
        return self._has_output

    def feed(self, chunk: bytes) -> None:
        if not isinstance(chunk, (bytes, bytearray)) or not chunk:
            return
        self._buffer.extend(chunk)
        self._drain(final=False)

    def close(self) -> None:
        self._drain(final=True)

    def _drain(self, *, final: bool) -> None:
        while True:
            cut = self._find_separator()
            if cut is None:
                break
            frame = bytes(self._buffer[: cut[0]])
            del self._buffer[: cut[1]]
            self._consume_frame(frame)
        if self._buffer and (final or len(self._buffer) > MAX_BUFFER_BYTES):
            if final:
                self._consume_frame(bytes(self._buffer))
            self._buffer.clear()

    def _find_separator(self) -> tuple[int, int] | None:
        found: tuple[int, int] | None = None
        for sep in _FRAME_SEPARATORS:
            index = self._buffer.find(sep)
            if index < 0:
                continue
            if found is None or index < found[0]:
                found = (index, index + len(sep))
        return found

    def _consume_frame(self, frame: bytes) -> None:
        text = frame.decode("utf-8", "replace")
        for line in text.replace("\r\n", "\n").split("\n"):
            if not line.startswith("data:"):
                continue
            payload = _frame_payload(line)
            if payload is None:
                continue
            fields = token_fields(payload.get("usage"))
            if has_tokens(fields):
                self._fields = fields
            if _has_delta_output(payload):
                self._has_output = True
            self._content_chars += _delta_chars(payload)
