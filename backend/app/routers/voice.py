from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import JSONResponse, Response

from app.ai import voice
from app.ai.voice import VoiceError
from app.ai.voice_config import STT_ALLOWED_MIME
from app.core.deps import CurrentUser, get_current_user
from app.schemas.voice import SttResultOut, TtsRequest

router = APIRouter(prefix="/voice", tags=["voice"])


def _voice_error_response(exc: VoiceError, request_id: str) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {"code": exc.code, "message": exc.message, "request_id": request_id}
    }
    return JSONResponse(body, status_code=exc.status_code)


@router.post("/tts")
async def speak(
    payload: TtsRequest,
    user: CurrentUser = Depends(get_current_user),
) -> Response:
    request_id = uuid.uuid4().hex
    try:
        if not await voice.rate_limited("tts", user.id):
            raise VoiceError("VOICE_RATE_LIMITED", "语音合成请求过于频繁", 429)
        audio = await voice.synthesize(payload.text, payload.voice, payload.rate)
    except VoiceError as exc:
        return _voice_error_response(exc, request_id)
    return Response(
        audio,
        media_type="audio/mpeg",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/stt", response_model=SttResultOut)
async def transcribe(
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
) -> Any:
    request_id = uuid.uuid4().hex
    cfg = voice.voice_settings()
    try:
        if not await voice.rate_limited("stt", user.id):
            raise VoiceError("VOICE_RATE_LIMITED", "语音识别请求过于频繁", 429)
        mime = (file.content_type or "").split(";")[0].strip().lower()
        if mime not in STT_ALLOWED_MIME:
            raise VoiceError("VOICE_UNSUPPORTED_MEDIA", "仅支持 WAV 音频", 422)
        content = await voice.read_upload_bounded(
            file, cfg.stt_max_audio_bytes, cfg.stt_read_chunk_bytes
        )
        result = await voice.transcribe(content, mime, file.filename)
    except VoiceError as exc:
        return _voice_error_response(exc, request_id)
    return SttResultOut(
        text=result["text"],
        model=result["model"],
        request_id=request_id,
    )
