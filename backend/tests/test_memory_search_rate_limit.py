import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from tests.conftest import auth_headers

API = "/api/v1/memories"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-other", username="other")


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


def test_search_rate_limited_returns_429(client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "memory_search_rate_per_minute", 3)
    for _ in range(3):
        response = client.post(f"{API}/search", headers=STUDENT, json={"query": "复习"})
        assert response.status_code == 200, response.text
    response = client.post(f"{API}/search", headers=STUDENT, json={"query": "复习"})
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "MEMORY_RATE_LIMITED"
    assert response.json()["error"]["message"] == "rate limited"


def test_search_rate_limit_is_per_user(client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "memory_search_rate_per_minute", 2)
    client.post(f"{API}/search", headers=STUDENT, json={"query": "a"})
    client.post(f"{API}/search", headers=STUDENT, json={"query": "b"})
    assert client.post(f"{API}/search", headers=STUDENT, json={"query": "c"}).status_code == 429
    # 其他用户配额独立，不受影响
    assert client.post(f"{API}/search", headers=OTHER, json={"query": "d"}).status_code == 200


def test_search_rate_limit_window_recovers(client: TestClient, monkeypatch):
    from app.ai import billing

    monkeypatch.setattr(settings, "memory_search_rate_per_minute", 1)
    assert client.post(f"{API}/search", headers=STUDENT, json={"query": "a"}).status_code == 200
    assert client.post(f"{API}/search", headers=STUDENT, json={"query": "b"}).status_code == 429
    # 滑窗过期后恢复（模拟窗口清空）
    billing.reset_rate_store()
    assert client.post(f"{API}/search", headers=STUDENT, json={"query": "c"}).status_code == 200


def test_search_rate_limit_default_is_conservative():
    # 冒烟实测 embed+rerank 全链路 <0.5s/次，上游免费档 RPM 配额未知 → 保守默认 12/min
    assert settings.memory_search_rate_per_minute == 12
