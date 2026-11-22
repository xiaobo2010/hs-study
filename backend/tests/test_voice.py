import asyncio
import struct

import pytest
from pydantic import SecretStr

import edge_tts
from app.ai import voice
from app.ai.voice_config import VoiceSettings, voice_settings
from tests.conftest import auth_headers


def build_wav(chunks):
    payload = b"WAVE" + b"".join(
        chunk_id
        + struct.pack("<I", len(body))
        + body
        + (b"\x00" if len(body) & 1 else b"")
        for chunk_id, body in chunks
    )
    return b"RIFF" + struct.pack("<I", len(payload)) + payload


def make_wav(
    seconds=1.0,
    channels=1,
    sample_rate=16000,
    bits=16,
    data_size=None,
    format_tag=1,
    block_align=None,
    byte_rate=None,
):
    if data_size is None:
        data_size = int(sample_rate * channels * bits // 8 * seconds)
    ba = block_align if block_align is not None else channels * bits // 8
    br = byte_rate if byte_rate is not None else sample_rate * ba
    fmt = struct.pack("<HHIIHH", format_tag, channels, sample_rate, br, ba, bits)
    return build_wav([(b"fmt ", fmt), (b"data", b"\x00" * data_size)])


def make_fake_edge(chunks=None, delay=0.0, error=None, close_flag=None):
    calls = []

    class FakeCommunicate:
        def __init__(self, text, voice=None, rate="+0%", **kwargs):
            calls.append({"text": text, "voice": voice, "rate": rate})

        async def stream(self):
            try:
                if delay:
                    await asyncio.sleep(delay)
                if error is not None:
                    raise error
                for chunk in chunks if chunks is not None else (b"ID3", b"\x11\x22"):
                    yield {"type": "audio", "data": chunk}
                yield {
                    "type": "SentenceBoundary",
                    "text": "x",
                    "offset": 0,
                    "duration": 1,
                }
            finally:
                if close_flag is not None:
                    close_flag["closed"] = True

    return FakeCommunicate, calls


def _tts(client, payload):
    return client.post("/api/v1/voice/tts", json=payload, headers=auth_headers())


def test_voice_settings_stt_model_locked():
    with pytest.raises(ValueError):
        VoiceSettings(_env_file=None, stt_model="Pro/PaidASR")


@pytest.mark.parametrize(
    "field,value",
    [
        ("tts_rate_limit_per_minute", 0),
        ("stt_rate_limit_per_minute", 0),
        ("max_outbound_concurrency", 0),
        ("tts_timeout_s", 0),
        ("stt_timeout_s", 0),
        ("tts_max_output_bytes", 0),
        ("stt_max_audio_bytes", 0),
        ("stt_max_audio_seconds", 0),
        ("stt_read_chunk_bytes", 0),
    ],
)
def test_voice_settings_rejects_non_positive_thresholds(field, value):
    with pytest.raises(ValueError):
        VoiceSettings(_env_file=None, **{field: value})


def test_voice_settings_reads_siliconflow_key_alias(monkeypatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "sk-test")
    cfg = VoiceSettings(_env_file=None)
    assert cfg.api_key.get_secret_value() == "sk-test"


def test_default_voice_follows_cjk_text():
    assert voice.default_voice("你好，世界") == "zh-CN-XiaoxiaoNeural"
    assert voice.default_voice("hello world") == "en-US-AriaNeural"


def test_tts_requires_identity(client):
    response = client.post("/api/v1/voice/tts", json={"text": "hi"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "missing_identity"


def test_tts_chinese_text_uses_default_zh_voice(client, monkeypatch):
    fake, calls = make_fake_edge()
    monkeypatch.setattr(edge_tts, "Communicate", fake)
    response = _tts(client, {"text": "今天天气不错"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("audio/mpeg")
    assert response.content == b"ID3\x11\x22"
    assert calls == [
        {"text": "今天天气不错", "voice": "zh-CN-XiaoxiaoNeural", "rate": "+0%"}
    ]


def test_tts_english_text_uses_default_en_voice(client, monkeypatch):
    fake, calls = make_fake_edge()
    monkeypatch.setattr(edge_tts, "Communicate", fake)
    response = _tts(client, {"text": "good morning"})
    assert response.status_code == 200
    assert calls[0]["voice"] == "en-US-AriaNeural"


@pytest.mark.parametrize("selected_voice", ["en-US-GuyNeural", "zh-CN-YunxiNeural"])
def test_tts_explicit_voice_and_rate_pass_through(client, monkeypatch, selected_voice):
    fake, calls = make_fake_edge()
    monkeypatch.setattr(edge_tts, "Communicate", fake)
    response = _tts(
        client,
        {"text": "good morning", "voice": selected_voice, "rate": "-20%"},
    )
    assert response.status_code == 200
    assert calls[0]["voice"] == selected_voice
    assert calls[0]["rate"] == "-20%"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"text": ""},
        {"text": " "},
        {"text": "x" * 1001},
        {"text": "hi", "voice": "zh-CN-BadVoice"},
        {"text": "hi", "rate": "+99%"},
    ],
)
def test_tts_rejects_invalid_payload(client, payload):
    response = _tts(client, payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] in ("validation_error", "VOICE_EMPTY_TEXT")


def test_tts_timeout_releases_stream(client, monkeypatch):
    cfg = voice_settings()
    monkeypatch.setattr(cfg, "tts_timeout_s", 0.2)
    close_flag = {"closed": False}
    fake, _calls = make_fake_edge(delay=2.0, close_flag=close_flag)
    monkeypatch.setattr(edge_tts, "Communicate", fake)
    response = _tts(client, {"text": "hi"})
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "VOICE_UPSTREAM_TIMEOUT"
    assert close_flag["closed"] is True


def test_tts_upstream_failure_neutral_error(client, monkeypatch):
    fake, _calls = make_fake_edge(error=RuntimeError("secret-token leaked"))
    monkeypatch.setattr(edge_tts, "Communicate", fake)
    response = _tts(client, {"text": "hi"})
    assert response.status_code == 502
    body = response.json()
    assert body["error"]["code"] == "VOICE_UPSTREAM_UNAVAILABLE"
    assert "secret-token" not in response.text


def test_tts_no_audio_received(client, monkeypatch):
    fake, _calls = make_fake_edge(chunks=[])
    monkeypatch.setattr(edge_tts, "Communicate", fake)
    response = _tts(client, {"text": "hi"})
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "VOICE_UPSTREAM_ERROR"


def test_tts_output_size_capped(client, monkeypatch):
    cfg = voice_settings()
    monkeypatch.setattr(cfg, "tts_max_output_bytes", 4)
    close_flag = {"closed": False}
    fake, _calls = make_fake_edge(chunks=[b"1234", b"5678"], close_flag=close_flag)
    monkeypatch.setattr(edge_tts, "Communicate", fake)
    response = _tts(client, {"text": "hi"})
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "VOICE_TTS_OUTPUT_TOO_LARGE"
    assert close_flag["closed"] is True


def test_tts_rate_limited_independent_limit(client, monkeypatch):
    cfg = voice_settings()
    monkeypatch.setattr(cfg, "tts_rate_limit_per_minute", 1)
    fake, calls = make_fake_edge()
    monkeypatch.setattr(edge_tts, "Communicate", fake)
    first = _tts(client, {"text": "first"})
    second = _tts(client, {"text": "second"})
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "VOICE_RATE_LIMITED"
    assert len(calls) == 1


def test_outbound_concurrency_capped(monkeypatch):
    active = {"now": 0, "max": 0}

    class FakeCommunicate:
        def __init__(self, text, voice=None, rate="+0%", **kwargs):
            pass

        async def stream(self):
            active["now"] += 1
            active["max"] = max(active["max"], active["now"])
            try:
                await asyncio.sleep(0.2)
                yield {"type": "audio", "data": b"x"}
            finally:
                active["now"] -= 1

    monkeypatch.setattr(edge_tts, "Communicate", FakeCommunicate)

    async def scenario():
        results = await asyncio.gather(
            *(voice.synthesize("hi", None, None) for _ in range(4))
        )
        assert all(results)

    asyncio.run(scenario())
    assert active["max"] == 2
