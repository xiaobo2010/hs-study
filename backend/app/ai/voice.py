from __future__ import annotations

import asyncio
import re
import struct
import weakref
from contextlib import suppress
from typing import Any

import httpx

from app.ai.voice_config import (
    STT_ALLOWED_MIME,
    STT_MODEL,
    TTS_ALLOWED_RATES,
    TTS_ALLOWED_VOICES,
    TTS_VOICE_EN_FEMALE,
    TTS_VOICE_ZH,
    voice_settings,
)

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
_WAV_RIFF = b"RIFF"
_WAV_WAVE = b"WAVE"
_WAV_FMT = b"fmt "
_WAV_DATA = b"data"
_WAV_FORMAT_PCM = 1
_WAV_BITS = 16
_SAMPLE_RATE_MIN = 8000
_SAMPLE_RATE_MAX = 48000


class VoiceError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


_slots_by_loop: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[int, asyncio.Semaphore]]" = (
    weakref.WeakKeyDictionary()
)


def _outbound_slot() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    slots = _slots_by_loop.get(loop)
    if slots is None:
        slots = {}
        _slots_by_loop[loop] = slots
    limit = voice_settings().max_outbound_concurrency
    sem = slots.get(limit)
    if sem is None:
        sem = asyncio.Semaphore(limit)
        slots[limit] = sem
    return sem


def default_voice(text: str) -> str:
    return TTS_VOICE_ZH if _CJK_RE.search(text) else TTS_VOICE_EN_FEMALE


def _validate_tts_input(text: str, voice: str | None, rate: str | None) -> None:
    if not text or not text.strip():
        raise VoiceError("VOICE_EMPTY_TEXT", "文本不能为空", 422)
    if len(text) > 1000:
        raise VoiceError("VOICE_TEXT_TOO_LONG", "文本过长", 422)
    if voice is not None and voice not in TTS_ALLOWED_VOICES:
        raise VoiceError("VOICE_UNSUPPORTED_VOICE", "不支持的语音", 422)
    if rate is not None and rate not in TTS_ALLOWED_RATES:
        raise VoiceError("VOICE_UNSUPPORTED_RATE", "不支持的速度", 422)


def validate_wav(content: bytes) -> None:
    cfg = voice_settings()
    if not content:
        raise VoiceError("VOICE_INVALID_AUDIO", "音频内容为空", 422)
    if len(content) > cfg.stt_max_audio_bytes:
        raise VoiceError(
            "VOICE_AUDIO_TOO_LARGE",
            f"音频超过 {cfg.stt_max_audio_bytes // (1024 * 1024)} MiB 上限",
            413,
        )
    if len(content) < 12 or content[0:4] != _WAV_RIFF or content[8:12] != _WAV_WAVE:
        raise VoiceError("VOICE_INVALID_AUDIO", "仅支持 WAV 音频", 422)

    riff_size = struct.unpack_from("<I", content, 4)[0]
    end = riff_size + 8
    if end != len(content):
        raise VoiceError("VOICE_INVALID_AUDIO", "WAV 文件结构损坏", 422)

    fmt: dict[str, int] | None = None
    data_size: int | None = None
    offset = 12
    while offset < end:
        if offset + 8 > end:
            raise VoiceError("VOICE_INVALID_AUDIO", "WAV 文件结构损坏", 422)
        chunk_id = content[offset : offset + 4]
        chunk_size = struct.unpack_from("<I", content, offset + 4)[0]
        body_end = offset + 8 + chunk_size
        padded_end = body_end + (chunk_size & 1)
        if padded_end > end:
            raise VoiceError("VOICE_INVALID_AUDIO", "WAV 文件结构损坏", 422)
        body = content[offset + 8 : body_end]
        if chunk_id == _WAV_FMT:
            if fmt is not None:
                raise VoiceError("VOICE_INVALID_AUDIO", "WAV 文件结构损坏", 422)
            if len(body) < 16:
                raise VoiceError("VOICE_INVALID_AUDIO", "WAV 格式数据不完整", 422)
            fmt = {
                "format_tag": struct.unpack_from("<H", body, 0)[0],
                "channels": struct.unpack_from("<H", body, 2)[0],
                "sample_rate": struct.unpack_from("<I", body, 4)[0],
                "byte_rate": struct.unpack_from("<I", body, 8)[0],
                "block_align": struct.unpack_from("<H", body, 12)[0],
                "bits": struct.unpack_from("<H", body, 14)[0],
            }
        elif chunk_id == _WAV_DATA:
            if data_size is not None:
                raise VoiceError("VOICE_INVALID_AUDIO", "WAV 文件结构损坏", 422)
            data_size = chunk_size
        offset = padded_end

    if fmt is None or data_size is None:
        raise VoiceError("VOICE_INVALID_AUDIO", "WAV 缺少必要数据", 422)
    if fmt["format_tag"] != _WAV_FORMAT_PCM:
        raise VoiceError("VOICE_INVALID_AUDIO", "仅支持 PCM 编码 WAV", 422)
    if fmt["channels"] != 1:
        raise VoiceError("VOICE_INVALID_AUDIO", "仅支持单声道音频", 422)
    if fmt["bits"] != _WAV_BITS:
        raise VoiceError("VOICE_INVALID_AUDIO", "仅支持 16 位 PCM 音频", 422)
    block_align = fmt["channels"] * fmt["bits"] // 8
    if fmt["block_align"] != block_align:
        raise VoiceError("VOICE_INVALID_AUDIO", "WAV 格式参数不一致", 422)
    if fmt["byte_rate"] != fmt["sample_rate"] * block_align:
        raise VoiceError("VOICE_INVALID_AUDIO", "WAV 格式参数不一致", 422)
    if not _SAMPLE_RATE_MIN <= fmt["sample_rate"] <= _SAMPLE_RATE_MAX:
        raise VoiceError("VOICE_INVALID_AUDIO", "采样率不在支持范围", 422)
    if data_size == 0:
        raise VoiceError("VOICE_INVALID_AUDIO", "WAV 缺少音频数据", 422)
    if data_size % block_align:
        raise VoiceError("VOICE_INVALID_AUDIO", "WAV 帧数据不完整", 422)
    duration = (data_size // block_align) / fmt["sample_rate"]
    if duration > cfg.stt_max_audio_seconds:
        raise VoiceError(
            "VOICE_AUDIO_TOO_LONG",
            f"音频超过 {int(cfg.stt_max_audio_seconds)} 秒上限",
            422,
        )


async def read_upload_bounded(file, max_bytes: int, chunk_bytes: int) -> bytes:
    buf = bytearray()
    while len(buf) <= max_bytes:
        piece = await file.read(chunk_bytes)
        if not piece:
            break
        buf += piece
    if len(buf) > max_bytes:
        raise VoiceError(
            "VOICE_AUDIO_TOO_LARGE",
            f"audio exceeds {max_bytes // (1024 * 1024)} MiB limit",
            413,
        )
    return bytes(buf)


async def synthesize(text: str, voice: str | None, rate: str | None) -> bytes:
    _validate_tts_input(text, voice, rate)
    cfg = voice_settings()
    chosen_voice = voice or default_voice(text)
    chosen_rate = rate or "+0%"

    async def _run() -> bytes:
        import edge_tts

        communicate = edge_tts.Communicate(text, voice=chosen_voice, rate=chosen_rate)
        buf = bytearray()
        stream = communicate.stream()
        try:
            async for message in stream:
                if message["type"] == "audio":
                    buf += message["data"]
                    if len(buf) > cfg.tts_max_output_bytes:
                        raise VoiceError(
                            "VOICE_TTS_OUTPUT_TOO_LARGE",
                            "合成音频超过大小上限",
                            502,
                        )
        finally:
            with suppress(Exception):
                await stream.aclose()
        if not buf:
            raise VoiceError(
                "VOICE_UPSTREAM_ERROR", "语音合成服务未返回音频", 502
            )
        return bytes(buf)

    async with _outbound_slot():
        try:
            return await asyncio.wait_for(_run(), timeout=cfg.tts_timeout_s)
        except asyncio.TimeoutError:
            raise VoiceError("VOICE_UPSTREAM_TIMEOUT", "语音合成超时", 504) from None
        except VoiceError:
            raise
        except asyncio.CancelledError:
            raise
        except Exception:
            raise VoiceError(
                "VOICE_UPSTREAM_UNAVAILABLE", "语音合成服务暂不可用", 502
            ) from None


async def transcribe(content: bytes, mime: str, filename: str | None) -> dict[str, Any]:
    cfg = voice_settings()
    if (mime or "").split(";")[0].strip().lower() not in STT_ALLOWED_MIME:
        raise VoiceError("VOICE_UNSUPPORTED_MEDIA", "仅支持 WAV 音频", 422)
    validate_wav(content)

    key = cfg.api_key.get_secret_value()
    if not key:
        raise VoiceError(
            "VOICE_UNCONFIGURED", "语音转写未配置", 503
        )

    files = {"file": (filename or "audio.wav", content, "audio/wav")}
    data = {"model": cfg.stt_model}
    timeout = httpx.Timeout(cfg.stt_timeout_s, connect=10.0)
    async with _outbound_slot():
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    cfg.stt_url,
                    files=files,
                    data=data,
                    headers={"Authorization": f"Bearer {key}"},
                )
        except httpx.TimeoutException:
            raise VoiceError("VOICE_UPSTREAM_TIMEOUT", "语音识别超时", 504) from None
        except Exception:
            raise VoiceError(
                "VOICE_UPSTREAM_UNAVAILABLE", "语音识别服务暂不可用", 502
            ) from None

    if response.status_code == 429:
        raise VoiceError("VOICE_UPSTREAM_BUSY", "语音识别服务繁忙，请稍后再试", 429)
    if response.status_code != 200:
        raise VoiceError(
            "VOICE_UPSTREAM_UNAVAILABLE", "语音识别服务暂不可用", 502
        )
    try:
        parsed = response.json()
    except ValueError:
        raise VoiceError("VOICE_UPSTREAM_ERROR", "语音识别服务异常", 502) from None
    if not isinstance(parsed, dict) or not isinstance(parsed.get("text"), str):
        raise VoiceError("VOICE_UPSTREAM_ERROR", "语音识别服务异常", 502) from None
    return {"text": parsed["text"], "model": STT_MODEL}


async def rate_limited(kind: str, user_id: int) -> bool:
    from app.ai import billing

    cfg = voice_settings()
    limit = (
        cfg.tts_rate_limit_per_minute if kind == "tts" else cfg.stt_rate_limit_per_minute
    )
    return await billing.rate_limited(f"voice:{kind}:{user_id}", limit)
