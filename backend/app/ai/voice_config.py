from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

STT_MODEL = "FunAudioLLM/SenseVoiceSmall"

STT_ENDPOINT_PATH = "/v1/audio/transcriptions"

STT_ALLOWED_MIME = frozenset(
    {"audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"}
)

TTS_VOICE_ZH = "zh-CN-XiaoxiaoNeural"
TTS_VOICE_ZH_MALE = "zh-CN-YunxiNeural"
TTS_VOICE_EN_FEMALE = "en-US-AriaNeural"
TTS_VOICE_EN_MALE = "en-US-GuyNeural"

TTS_ALLOWED_VOICES = (TTS_VOICE_ZH, TTS_VOICE_ZH_MALE, TTS_VOICE_EN_FEMALE, TTS_VOICE_EN_MALE)
TTS_ALLOWED_RATES = ("-20%", "+0%", "+20%")

WAV_MAX_BYTES = 10 * 1024 * 1024
WAV_MAX_SECONDS = 60.0


class VoiceSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="VOICE_", env_file=".env", extra="ignore", populate_by_name=True
    )

    base_url: str = "https://api.siliconflow.cn"
    api_key: SecretStr = Field(default="", validation_alias="SILICONFLOW_API_KEY")
    stt_model: str = STT_MODEL
    tts_rate_limit_per_minute: int = Field(default=12, ge=1)
    stt_rate_limit_per_minute: int = Field(default=6, ge=1)
    max_outbound_concurrency: int = Field(default=2, ge=1)
    tts_timeout_s: float = Field(default=20.0, gt=0)
    stt_timeout_s: float = Field(default=30.0, gt=0)
    tts_max_output_bytes: int = Field(default=4 * 1024 * 1024, ge=1)
    stt_max_audio_bytes: int = Field(default=WAV_MAX_BYTES, ge=1)
    stt_max_audio_seconds: float = Field(default=WAV_MAX_SECONDS, gt=0)
    stt_read_chunk_bytes: int = Field(default=256 * 1024, ge=1)

    @model_validator(mode="after")
    def _lock_stt_model(self) -> "VoiceSettings":
        if self.stt_model != STT_MODEL:
            raise ValueError(f"stt model is fixed to {STT_MODEL}")
        return self

    @property
    def stt_url(self) -> str:
        return f"{self.base_url.rstrip('/')}{STT_ENDPOINT_PATH}"


@lru_cache
def voice_settings() -> VoiceSettings:
    return VoiceSettings()
