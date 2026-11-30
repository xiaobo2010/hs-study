from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_port: int = 8310
    database_url: str = "sqlite+aiosqlite:///./hs_study.db"
    schema_auto_create: bool = False
    redis_url: str = ""
    trusted_header: bool = False
    session_ttl_seconds: int = 604800
    cookie_name: str = "sid"
    cookie_secure: bool = True
    session_cookie_path: str = "/"
    storage_dir: str = "data/uploads"
    tencent_ocr_secret_id: str = ""
    tencent_ocr_secret_key: str = ""
    tencent_ocr_region: str = "ap-guangzhou"
    storage_mb_free: int = 1024
    storage_mb_premium: int = 10240
    storage_mb_ultra: int = 20480
    storage_mb_owner: int = 51200
    asset_max_mb_free: int = 10
    asset_max_mb_premium: int = 25
    asset_max_mb_ultra: int = 50
    asset_max_mb_owner: int = 100
    pdf_cjk_font_path: str = "/usr/share/fonts/truetype/arphic/uming.ttc"
    job_lease_seconds: int = 300
    job_max_attempts: int = 3
    job_max_active_per_user: int = Field(default=20, gt=0)
    job_submit_rate_per_minute: int = Field(default=30, gt=0)
    readiness_timeout_seconds: float = Field(default=2.0, gt=0, le=10)
    memory_search_rate_per_minute: int = 12
    memory_upstream_concurrency: int = 4
    tavily_api_key: str = ""
    tavily_api_key_file: str = ""
    web_search_timeout_s: float = 10.0
    web_search_extract_timeout_s: float = 8.0
    web_search_upstream_concurrency: int = 4
    web_search_rate_per_minute: int = 12

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
