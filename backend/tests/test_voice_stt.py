import struct

import httpx
import pytest
from pydantic import SecretStr

import edge_tts
from app.ai import voice
from app.ai.voice_config import STT_MODEL, voice_settings
from tests.conftest import auth_headers
from tests.test_voice import build_wav, make_fake_edge, make_wav


class FakeResponse:
    def __init__(self, status_code=200, payload=None, json_error=False):
        self.status_code = status_code
        self._payload = payload
        self._json_error = json_error

    def json(self):
        if self._json_error:
            raise ValueError("no json")
        return self._payload


def make_fake_stt(response=None, error=None):
    captured = {}

    class FakeAsyncClient:
        def __init__(self, timeout=None):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, files=None, data=None, headers=None):
            captured["url"] = url
            captured["files"] = files
            captured["data"] = data
            captured["headers"] = headers
            if error is not None:
                raise error
            return response

    return captured, FakeAsyncClient


def _stt(client, content, mime="audio/wav", name="clip.wav"):
    return client.post(
        "/api/v1/voice/stt",
        headers=auth_headers(),
        files={"file": (name, content, mime)},
    )


def _configured(monkeypatch):
    cfg = voice_settings()
    monkeypatch.setattr(cfg, "api_key", SecretStr("sk-test"))
    return cfg


def _forbid_http(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("upstream http must not be called")

    monkeypatch.setattr(voice.httpx, "AsyncClient", boom)


def test_stt_requires_identity(client):
    response = client.post(
        "/api/v1/voice/stt",
        files={"file": ("a.wav", make_wav(), "audio/wav")},
    )
    assert response.status_code == 401


def test_stt_success_returns_transcription(client, monkeypatch):
    _configured(monkeypatch)
    wav = make_wav(seconds=2.0)
    captured, fake_client = make_fake_stt(
        response=FakeResponse(payload={"text": "你好，世界"})
    )
    monkeypatch.setattr(voice.httpx, "AsyncClient", fake_client)

    response = _stt(client, wav)
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "你好，世界"
    assert body["model"] == STT_MODEL
    assert body["requestId"]

    assert captured["url"] == voice_settings().stt_url
    assert captured["data"] == {"model": STT_MODEL}
    filename, content, mime = captured["files"]["file"]
    assert filename == "clip.wav"
    assert content == wav
    assert mime == "audio/wav"
    assert captured["headers"]["Authorization"] == "Bearer sk-test"


def test_stt_missing_file_field(client, monkeypatch):
    _configured(monkeypatch)
    response = client.post("/api/v1/voice/stt", headers=auth_headers())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_stt_unconfigured_returns_neutral_error(client, monkeypatch):
    cfg = voice_settings()
    monkeypatch.setattr(cfg, "api_key", SecretStr(""))
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav())
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "VOICE_UNCONFIGURED"


def test_stt_rejects_non_wav_mime(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    response = _stt(client, b"ID3 fake mp3", mime="audio/mpeg")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_UNSUPPORTED_MEDIA"


def test_stt_rejects_non_wav_payload(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    response = _stt(client, b"not a wav at all")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_truncated_wav_header(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    wav = make_wav(seconds=0.5)
    response = _stt(client, wav[:20])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_stereo_wav(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav(channels=2))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_forged_byte_rate(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav(seconds=1.0, byte_rate=480000000))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_truncated_data_body(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav(seconds=2.0)[:-1000])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_data_declared_beyond_file(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    wav = make_wav(seconds=1.0)
    forged = wav[:40] + struct.pack("<I", 160000) + wav[44:]
    response = _stt(client, forged)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_unsupported_encoding(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav(format_tag=3))
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "VOICE_INVALID_AUDIO"
    assert "PCM" in body["message"]


def test_stt_rejects_wrong_bits(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav(bits=8))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_wrong_block_align(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav(block_align=4))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


@pytest.mark.parametrize("sample_rate", [1, 1000000])
def test_stt_rejects_extreme_sample_rate(client, monkeypatch, sample_rate):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav(sample_rate=sample_rate))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def _fmt_body():
    return make_wav()[20:36]


def test_stt_rejects_duplicate_fmt_chunk(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    forged = build_wav(
        [(b"fmt ", _fmt_body()), (b"fmt ", _fmt_body()), (b"data", b"\x00" * 16)]
    )
    response = _stt(client, forged)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_duplicate_data_chunk(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    forged = build_wav(
        [(b"fmt ", _fmt_body()), (b"data", b"\x00" * 16), (b"data", b"\x00" * 16)]
    )
    response = _stt(client, forged)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_missing_data_chunk(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    forged = build_wav([(b"fmt ", _fmt_body()), (b"LIST", b"info")])
    response = _stt(client, forged)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_empty_data_chunk(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    forged = build_wav([(b"fmt ", _fmt_body()), (b"data", b"")])
    response = _stt(client, forged)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_partial_frame_data(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav(data_size=3))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_rejects_trailing_garbage(client, monkeypatch):
    _configured(monkeypatch)
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav() + b"\x00\x00")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_INVALID_AUDIO"


def test_stt_accepts_common_sample_rates(client, monkeypatch):
    _configured(monkeypatch)
    captured, fake_client = make_fake_stt(
        response=FakeResponse(payload={"text": "ok"})
    )
    monkeypatch.setattr(voice.httpx, "AsyncClient", fake_client)
    for sample_rate in (8000, 16000, 24000, 44100, 48000):
        response = _stt(client, make_wav(sample_rate=sample_rate))
        assert response.status_code == 200, sample_rate


def test_stt_rejects_overlong_audio(client, monkeypatch):
    cfg = _configured(monkeypatch)
    monkeypatch.setattr(cfg, "stt_max_audio_seconds", 1.0)
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav(seconds=2.0))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VOICE_AUDIO_TOO_LONG"


def test_stt_rejects_oversize_upload(client, monkeypatch):
    cfg = _configured(monkeypatch)
    monkeypatch.setattr(cfg, "stt_max_audio_bytes", 1024)
    monkeypatch.setattr(cfg, "stt_read_chunk_bytes", 256)
    _forbid_http(monkeypatch)
    response = _stt(client, make_wav(seconds=0.1, data_size=4096))
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "VOICE_AUDIO_TOO_LARGE"


def test_stt_upstream_busy(client, monkeypatch):
    _configured(monkeypatch)
    _captured, fake_client = make_fake_stt(response=FakeResponse(status_code=429))
    monkeypatch.setattr(voice.httpx, "AsyncClient", fake_client)
    response = _stt(client, make_wav())
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "VOICE_UPSTREAM_BUSY"


def test_stt_upstream_timeout(client, monkeypatch):
    _configured(monkeypatch)
    _captured, fake_client = make_fake_stt(error=httpx.ReadTimeout("read timed out"))
    monkeypatch.setattr(voice.httpx, "AsyncClient", fake_client)
    response = _stt(client, make_wav())
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "VOICE_UPSTREAM_TIMEOUT"


def test_stt_upstream_invalid_response(client, monkeypatch):
    _configured(monkeypatch)
    _captured, fake_client = make_fake_stt(
        response=FakeResponse(payload={"unexpected": 1})
    )
    monkeypatch.setattr(voice.httpx, "AsyncClient", fake_client)
    response = _stt(client, make_wav())
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "VOICE_UPSTREAM_ERROR"


def test_stt_upstream_error_does_not_leak_details(client, monkeypatch):
    _configured(monkeypatch)
    _captured, fake_client = make_fake_stt(
        response=FakeResponse(
            status_code=400, payload={"message": "secret upstream detail"}
        )
    )
    monkeypatch.setattr(voice.httpx, "AsyncClient", fake_client)
    response = _stt(client, make_wav())
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "VOICE_UPSTREAM_UNAVAILABLE"
    assert "secret" not in response.text
    assert "siliconflow" not in response.text
    assert "sk-test" not in response.text


def test_stt_local_rate_limit(client, monkeypatch):
    cfg = _configured(monkeypatch)
    monkeypatch.setattr(cfg, "stt_rate_limit_per_minute", 1)
    _captured, fake_client = make_fake_stt(
        response=FakeResponse(payload={"text": "one"})
    )
    monkeypatch.setattr(voice.httpx, "AsyncClient", fake_client)

    first = _stt(client, make_wav())
    second = _stt(client, make_wav())
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "VOICE_RATE_LIMITED"


def test_stt_and_tts_rate_limits_are_independent(client, monkeypatch):
    cfg = _configured(monkeypatch)
    monkeypatch.setattr(cfg, "stt_rate_limit_per_minute", 1)
    monkeypatch.setattr(cfg, "tts_rate_limit_per_minute", 1)
    _captured, fake_client = make_fake_stt(
        response=FakeResponse(payload={"text": "one"})
    )
    monkeypatch.setattr(voice.httpx, "AsyncClient", fake_client)
    fake_edge, _edge_calls = make_fake_edge()
    monkeypatch.setattr(edge_tts, "Communicate", fake_edge)

    assert _stt(client, make_wav()).status_code == 200
    assert _stt(client, make_wav()).status_code == 429

    tts = client.post(
        "/api/v1/voice/tts", json={"text": "hi"}, headers=auth_headers()
    )
    assert tts.status_code == 200
    stt_again = _stt(client, make_wav())
    assert stt_again.status_code == 429
    tts_again = client.post(
        "/api/v1/voice/tts", json={"text": "hi"}, headers=auth_headers()
    )
    assert tts_again.status_code == 429
