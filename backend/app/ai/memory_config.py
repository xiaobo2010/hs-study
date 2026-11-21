from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

EMBEDDING_DIM = 1024


class MemorySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MEM_", env_file=".env", extra="ignore", populate_by_name=True
    )

    base_url: str = "https://api.siliconflow.cn"
    embeddings_model: str = "BAAI/bge-m3"
    rerank_model: str = "BAAI/bge-reranker-v2-m3"
    api_key: SecretStr = Field(default="", validation_alias="SILICONFLOW_API_KEY")
    request_timeout_s: float = 30.0
    batch_size: int = 32
    max_concurrency: int = 4
    max_retries: int = 3
    retry_backoff_base_s: float = 0.5

    @property
    def embedding_dim(self) -> int:
        return EMBEDDING_DIM

    @model_validator(mode="after")
    def _reject_pro_models(self) -> "MemorySettings":
        for label, model_id in (
            ("embeddings_model", self.embeddings_model),
            ("rerank_model", self.rerank_model),
        ):
            if not model_id:
                raise ValueError(f"{label} must not be empty")
            if model_id.startswith("Pro/"):
                raise ValueError(
                    f"{label} must not use a paid 'Pro/' model: {model_id}"
                )
        return self


@lru_cache
def memory_settings() -> MemorySettings:
    return MemorySettings()
