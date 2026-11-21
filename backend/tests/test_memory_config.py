import pytest
from pydantic import ValidationError

from app.ai.memory_config import EMBEDDING_DIM, MemorySettings
from app.core.memory_quota import (
    MEMORY_LIMIT_FREE,
    MEMORY_LIMIT_OWNER,
    MEMORY_LIMIT_PREMIUM,
    limit_for,
)


def test_defaults():
    settings = MemorySettings(_env_file=None)
    assert settings.base_url == "https://api.siliconflow.cn"
    assert settings.embeddings_model == "BAAI/bge-m3"
    assert settings.rerank_model == "BAAI/bge-reranker-v2-m3"
    assert settings.embedding_dim == EMBEDDING_DIM == 1024
    assert settings.batch_size == 32
    assert settings.request_timeout_s == 30.0
    assert settings.max_retries == 3


def test_api_key_reads_siliconflow_env(monkeypatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "sk-test-key")
    settings = MemorySettings(_env_file=None)
    assert settings.api_key.get_secret_value() == "sk-test-key"


def test_mem_env_prefix_overrides_base_url(monkeypatch):
    monkeypatch.setenv("MEM_BASE_URL", "http://localhost:9")
    settings = MemorySettings(_env_file=None)
    assert settings.base_url == "http://localhost:9"


def test_pro_model_rejected():
    with pytest.raises(ValidationError):
        MemorySettings(_env_file=None, embeddings_model="Pro/BAAI/bge-m3")
    with pytest.raises(ValidationError):
        MemorySettings(_env_file=None, rerank_model="Pro/BAAI/bge-reranker-v2-m3")


def test_empty_model_rejected():
    with pytest.raises(ValidationError):
        MemorySettings(_env_file=None, embeddings_model="")


def test_repr_hides_api_key():
    settings = MemorySettings(_env_file=None, api_key="sk-super-secret")
    assert "sk-super-secret" not in repr(settings)
    assert "sk-super-secret" not in str(settings.model_dump())


def test_quota_limit_for():
    assert MEMORY_LIMIT_FREE == 200
    assert MEMORY_LIMIT_PREMIUM == 5000
    assert MEMORY_LIMIT_OWNER is None
    assert limit_for("free") == 200
    assert limit_for("premium") == 5000
    assert limit_for("owner") is None
    assert limit_for(None) == 200
