import json
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class AiSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AI_", env_file=".env", extra="ignore")

    upstream_base_url: str = ""
    upstream_api_key: str = ""
    master_key: str = ""
    default_model: str = ""
    models: str = ""
    model_rates: str = "{}"
    request_timeout_s: float = 120.0
    max_concurrency: int = 8
    plan_group_map: str = '{"admins":"owner","study-premium":"premium","study-ultra":"ultra"}'
    monthly_af_free: int = 500
    monthly_af_premium: int = 3000
    monthly_af_ultra: int = 6000
    monthly_af_owner: int = 0
    daily_af_free: int = 50
    daily_af_premium: int = 200
    daily_af_ultra: int = 400
    daily_af_owner: int = 0
    key_cache_ttl_s: float = 30.0
    quota_tz: str = "Asia/Shanghai"
    rate_limit_per_minute: int = 60
    rate_multiplier_free: int = 1
    rate_multiplier_premium: int = 3
    rate_multiplier_ultra: int = 5
    rate_multiplier_owner: int = 0
    max_messages: int = 100
    max_message_chars: int = 100_000
    max_prompt_chars: int = 200_000
    max_output_default: int = 4096
    max_output_cap: int = 32_768
    max_image_parts: int = 8
    image_token_budget: int = 1600
    max_response_bytes: int = 4 * 1024 * 1024
    max_response_chars: int = 1_000_000
    ocr_mode: str = "auto"
    ocr_vision_model: str = ""
    ocr_vision_prompt: str = "逐行识别并输出图片中的所有文字，保留原有换行与段落，不要添加任何解释。"
    ocr_max_image_bytes: int = 8 * 1024 * 1024
    af_ocr_fixed: int = 2
    ocr_rate_limit_per_minute: int = 20
    model_plan_gate: str = "{}"

    @property
    def model_allowlist(self) -> list[str]:
        return [item.strip() for item in self.models.split(",") if item.strip()]

    @property
    def plan_map(self) -> dict[str, str]:
        return _str_map(self.plan_group_map)

    @property
    def model_gate(self) -> dict[str, str]:
        return _str_map(self.model_plan_gate)

    def rate_multiplier_for(self, plan: str | None) -> int:
        if plan == "owner":
            return self.rate_multiplier_owner
        if plan == "ultra":
            return self.rate_multiplier_ultra
        if plan == "premium":
            return self.rate_multiplier_premium
        return self.rate_multiplier_free


def _str_map(raw: str) -> dict[str, str]:
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {str(key): value for key, value in parsed.items() if isinstance(value, str)}


@lru_cache
def ai_settings() -> AiSettings:
    return AiSettings()
