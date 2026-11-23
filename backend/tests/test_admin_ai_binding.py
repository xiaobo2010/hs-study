import asyncio

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai import providers
from app.ai.config import ai_settings
from app.db.engine import SessionLocal
from app.models.ai import AiModel, AiProvider
from tests.conftest import auth_headers

OWNER = auth_headers(uid="uid-ai-binding", username="ai-binding", groups="study-users,admins")
BASE = "/api/v1/admin/ai"


@pytest.fixture()
def master_key(monkeypatch: pytest.MonkeyPatch) -> str:
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(ai_settings(), "master_key", key)
    monkeypatch.setattr(ai_settings(), "upstream_api_key", "")
    return key


def create_provider(client: TestClient, name: str, base_url: str = "https://api.example.com/v1") -> dict:
    response = client.post(
        f"{BASE}/providers",
        headers=OWNER,
        json={"name": name, "baseUrl": base_url, "apiKey": "sk-binding-secret"},
    )
    assert response.status_code == 201, response.text
    return response.json()["provider"]


def create_model(client: TestClient, provider_id: int, name: str = "platform-model") -> dict:
    response = client.post(
        f"{BASE}/models",
        headers=OWNER,
        json={
            "name": name,
            "rate": 2.5,
            "providerId": provider_id,
            "upstreamName": "vendor-model",
            "displayName": "平台模型",
            "contextWindow": 128000,
            "maxOutputTokens": 8192,
            "capabilities": ["text", "vision", "reasoning"],
            "reasoningEfforts": ["low", "medium", "high"],
            "defaultReasoningEffort": "medium",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["model"]


def insert_legacy_model(name: str = "legacy-model", rate: float = 1.25) -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            row = AiModel(name=name, rate=rate, display_name="遗留模型", min_plan="premium")
            db.add(row)
            await db.commit()
            await db.refresh(row)
            return row.id

    return asyncio.run(run())


def test_create_model_requires_existing_provider_binding(client: TestClient, master_key: str) -> None:
    provider = create_provider(client, "bind-provider")

    missing_binding = client.post(
        f"{BASE}/models", headers=OWNER, json={"name": "no-binding", "rate": 1}
    )
    assert missing_binding.status_code == 422

    unknown_provider = client.post(
        f"{BASE}/models",
        headers=OWNER,
        json={"name": "unknown-provider", "rate": 1, "providerId": 99999, "upstreamName": "x"},
    )
    assert unknown_provider.status_code == 422
    assert unknown_provider.json()["error"]["code"] == "provider_not_found"

    model = create_model(client, provider["id"])
    assert model["providerId"] == provider["id"]
    assert model["providerName"] == "bind-provider"
    assert model["upstreamName"] == "vendor-model"
    assert model["bindingStatus"] == "bound"
    assert model["contextWindow"] == 128000
    assert model["maxOutputTokens"] == 8192
    assert model["capabilities"] == ["text", "vision", "reasoning"]
    assert model["reasoningEfforts"] == ["low", "medium", "high"]
    assert model["defaultReasoningEffort"] == "medium"

    listed = client.get(f"{BASE}/models", headers=OWNER).json()["items"]
    item = next(row for row in listed if row["name"] == "platform-model")
    assert item["providerName"] == "bind-provider"
    assert item["bindingStatus"] == "bound"


def test_model_uniqueness_survives_multiple_upstreams(client: TestClient, master_key: str) -> None:
    first = create_provider(client, "first-provider")
    second = create_provider(client, "second-provider", "https://api.second.example/v1")

    create_model(client, first["id"], name="shared-platform-id")
    duplicate = client.post(
        f"{BASE}/models",
        headers=OWNER,
        json={
            "name": "shared-platform-id",
            "rate": 1,
            "providerId": second["id"],
            "upstreamName": "same-upstream-name",
        },
    )
    assert duplicate.status_code == 409

    second_model = create_model(client, second["id"], name="other-platform-id")
    assert second_model["upstreamName"] == "vendor-model"


def test_patch_binding_and_reasoning_validation(client: TestClient, master_key: str) -> None:
    provider = create_provider(client, "patch-provider")
    model = create_model(client, provider["id"])

    bad_default = client.patch(
        f"{BASE}/models/{model['id']}",
        headers=OWNER,
        json={"defaultReasoningEffort": "max"},
    )
    assert bad_default.status_code == 422

    no_reasoning_capability = client.patch(
        f"{BASE}/models/{model['id']}",
        headers=OWNER,
        json={"capabilities": ["text"]},
    )
    assert no_reasoning_capability.status_code == 422

    updated = client.patch(
        f"{BASE}/models/{model['id']}",
        headers=OWNER,
        json={
            "capabilities": ["text"],
            "defaultReasoningEffort": None,
            "reasoningEfforts": [],
            "rate": 4,
            "upstreamName": "vendor-model-v2",
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()["model"]
    assert body["capabilities"] == ["text"]
    assert body["defaultReasoningEffort"] is None
    assert body["upstreamName"] == "vendor-model-v2"

    pricing = client.get("/api/v1/ai/pricing", headers=auth_headers()).json()
    assert pricing["models"]["platform-model"] == 4.0
    models = client.get("/api/v1/ai/models", headers=auth_headers()).json()
    assert models["modelInfo"]["platform-model"]["capabilities"] == ["text"]
    assert models["modelInfo"]["platform-model"]["contextWindow"] == 128000
    assert models["modelInfo"]["platform-model"]["defaultReasoningEffort"] is None

    legacy_id = insert_legacy_model()
    incomplete = client.patch(
        f"{BASE}/models/{legacy_id}", headers=OWNER, json={"providerId": provider["id"]}
    )
    assert incomplete.status_code == 422
    assert incomplete.json()["error"]["code"] == "binding_incomplete"

    bound = client.patch(
        f"{BASE}/models/{legacy_id}",
        headers=OWNER,
        json={"providerId": provider["id"], "upstreamName": "legacy-upstream"},
    )
    assert bound.status_code == 200, bound.text
    assert bound.json()["model"]["bindingStatus"] == "bound"
    assert bound.json()["model"]["providerName"] == "patch-provider"


def test_legacy_model_is_pending_until_bound_and_survives_deletion(
    client: TestClient, master_key: str
) -> None:
    provider = create_provider(client, "legacy-provider")
    model = create_model(client, provider["id"], name="bound-model")
    legacy_id = insert_legacy_model()

    listed = client.get(f"{BASE}/models", headers=OWNER).json()["items"]
    legacy = next(row for row in listed if row["id"] == legacy_id)
    assert legacy["name"] == "legacy-model"
    assert legacy["displayName"] == "遗留模型"
    assert legacy["minPlan"] == "premium"
    assert legacy["rate"] == 1.25
    assert legacy["providerId"] is None
    assert legacy["providerName"] is None
    assert legacy["upstreamName"] is None
    assert legacy["bindingStatus"] == "pending"
    assert legacy["capabilities"] == []

    deleted = client.delete(f"{BASE}/providers/{provider['id']}", headers=OWNER)
    assert deleted.status_code == 204

    listed = client.get(f"{BASE}/models", headers=OWNER).json()["items"]
    detached = next(row for row in listed if row["id"] == model["id"])
    assert detached["providerId"] is None
    assert detached["upstreamName"] == "vendor-model"
    assert detached["bindingStatus"] == "pending"
    assert detached["name"] == "bound-model"


def test_discover_models_reads_real_upstream_and_marks_unknown_metadata(
    client: TestClient, master_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = create_provider(client, "discover-provider", "https://discover.example/v1")
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization", "")
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "vendor-chat",
                        "display_name": "Vendor Chat",
                        "context_length": 65536,
                        "max_output_tokens": 4096,
                        "capabilities": ["text", "reasoning", "unknown-thing"],
                        "reasoning_efforts": ["low", "high"],
                        "rate": 1.5,
                    },
                    {"id": "vendor-bare"},
                ]
            },
        )

    def factory(candidate: providers.ProviderCandidate) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=candidate.base_url,
            headers={"Authorization": f"Bearer {candidate.api_key}"},
            transport=httpx.MockTransport(handler),
        )

    monkeypatch.setattr(providers, "_discovery_client", factory)
    response = client.post(f"{BASE}/providers/{provider['id']}/discover-models", headers=OWNER)
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert seen["url"] == "https://discover.example/v1/models"
    assert seen["auth"] == "Bearer sk-binding-secret"

    rich, bare = items
    assert rich["upstreamName"] == "vendor-chat"
    assert rich["name"] == "Vendor Chat"
    assert rich["contextWindow"] == 65536
    assert rich["maxOutputTokens"] == 4096
    assert rich["capabilities"] == ["text", "reasoning"]
    assert rich["reasoningEfforts"] == ["low", "high"]
    assert rich["reasoningEffortsKnown"] is True
    assert rich["defaultReasoningEffort"] is None
    assert rich["rate"] == 1.5

    assert bare["upstreamName"] == "vendor-bare"
    assert bare["name"] is None
    assert bare["contextWindow"] is None
    assert bare["maxOutputTokens"] is None
    assert bare["capabilities"] == []
    assert bare["reasoningEfforts"] == []
    assert bare["reasoningEffortsKnown"] is False
    assert bare["defaultReasoningEffort"] is None
    assert bare["rate"] is None


def test_discover_models_parses_explicit_effort_metadata_only(
    client: TestClient, master_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = create_provider(client, "metadata-provider", "https://metadata.example/v1")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "m-camel",
                        "reasoningEfforts": ["low", "high"],
                        "defaultReasoningEffort": "high",
                    },
                    {"id": "m-thinking", "thinking_efforts": ["fast", "deep"]},
                    {
                        "id": "m-nested",
                        "reasoning": {"efforts": ["minimal", "full"], "default": "full"},
                    },
                    {
                        "id": "m-schema",
                        "schema": {
                            "properties": {
                                "reasoning_effort": {
                                    "type": "string",
                                    "enum": ["low", "medium"],
                                }
                            }
                        },
                    },
                    {
                        "id": "m-namespaced-level",
                        "schema": {
                            "properties": {
                                "reasoning": {
                                    "properties": {
                                        "level": {
                                            "type": "string",
                                            "enum": ["low", "high"],
                                        }
                                    }
                                }
                            }
                        },
                    },
                    {"id": "m-supported", "supported_parameters": ["reasoning"]},
                    {
                        "id": "m-supported-effort",
                        "supported_parameters": ["reasoning_effort"],
                    },
                    {"id": "m-empty", "reasoning_efforts": []},
                    {
                        "id": "m-invalid-enum",
                        "schema": {"properties": {"reasoning_effort": {"enum": [1, 2]}}},
                    },
                    {
                        "id": "m-log-level",
                        "schema": {
                            "properties": {
                                "log_level": {"type": "string", "enum": ["debug", "info"]}
                            }
                        },
                    },
                    {"id": "demo-reasoner"},
                ]
            },
        )

    def factory(candidate: providers.ProviderCandidate) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=candidate.base_url, transport=httpx.MockTransport(handler)
        )

    monkeypatch.setattr(providers, "_discovery_client", factory)
    response = client.post(f"{BASE}/providers/{provider['id']}/discover-models", headers=OWNER)
    assert response.status_code == 200, response.text
    items = {item["upstreamName"]: item for item in response.json()["items"]}

    assert items["m-camel"]["reasoningEfforts"] == ["low", "high"]
    assert items["m-camel"]["reasoningEffortsKnown"] is True
    assert items["m-camel"]["defaultReasoningEffort"] == "high"
    assert "reasoning" in items["m-camel"]["capabilities"]

    assert items["m-thinking"]["reasoningEfforts"] == ["fast", "deep"]
    assert items["m-thinking"]["reasoningEffortsKnown"] is True

    assert items["m-nested"]["reasoningEfforts"] == ["minimal", "full"]
    assert items["m-nested"]["reasoningEffortsKnown"] is True
    assert items["m-nested"]["defaultReasoningEffort"] == "full"

    assert items["m-schema"]["reasoningEfforts"] == ["low", "medium"]
    assert items["m-schema"]["reasoningEffortsKnown"] is True

    assert items["m-namespaced-level"]["reasoningEfforts"] == ["low", "high"]
    assert items["m-namespaced-level"]["reasoningEffortsKnown"] is True

    assert items["m-supported"]["reasoningEfforts"] == []
    assert items["m-supported"]["reasoningEffortsKnown"] is False
    assert items["m-supported"]["capabilities"] == ["reasoning"]

    assert items["m-supported-effort"]["reasoningEfforts"] == []
    assert items["m-supported-effort"]["reasoningEffortsKnown"] is False
    assert items["m-supported-effort"]["capabilities"] == ["reasoning"]

    assert items["m-empty"]["reasoningEfforts"] == []
    assert items["m-empty"]["reasoningEffortsKnown"] is True

    assert items["m-invalid-enum"]["reasoningEfforts"] == []
    assert items["m-invalid-enum"]["reasoningEffortsKnown"] is False

    assert items["m-log-level"]["reasoningEfforts"] == []
    assert items["m-log-level"]["reasoningEffortsKnown"] is False
    assert items["m-log-level"]["capabilities"] == []

    assert items["demo-reasoner"]["reasoningEfforts"] == []
    assert items["demo-reasoner"]["reasoningEffortsKnown"] is False
    assert items["demo-reasoner"]["capabilities"] == []


def test_discover_models_errors_are_sanitized(
    client: TestClient, master_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = create_provider(client, "broken-provider", "https://broken.example/v1")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="upstream exploded sk-binding-secret")

    def factory(candidate: providers.ProviderCandidate) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=candidate.base_url, transport=httpx.MockTransport(handler)
        )

    monkeypatch.setattr(providers, "_discovery_client", factory)
    response = client.post(f"{BASE}/providers/{provider['id']}/discover-models", headers=OWNER)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "AI_UPSTREAM_UNAVAILABLE"
    assert "sk-binding-secret" not in response.text
    assert "upstream exploded" not in response.text


def test_discover_models_rejects_oversized_response(
    client: TestClient, master_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = create_provider(client, "huge-provider", "https://huge.example/v1")
    payload = {"data": [{"id": "x" * (providers.DISCOVERY_MAX_BYTES + 1024)}]}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    def factory(candidate: providers.ProviderCandidate) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=candidate.base_url, transport=httpx.MockTransport(handler)
        )

    monkeypatch.setattr(providers, "_discovery_client", factory)
    response = client.post(f"{BASE}/providers/{provider['id']}/discover-models", headers=OWNER)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "AI_UPSTREAM_ERROR"


def test_discover_models_does_not_follow_redirects(
    client: TestClient, master_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = create_provider(client, "redirect-provider", "https://redirect.example/v1")
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data"})

    def factory(candidate: providers.ProviderCandidate) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=candidate.base_url,
            follow_redirects=False,
            transport=httpx.MockTransport(handler),
        )

    monkeypatch.setattr(providers, "_discovery_client", factory)
    response = client.post(f"{BASE}/providers/{provider['id']}/discover-models", headers=OWNER)
    assert response.status_code == 502
    assert calls == ["https://redirect.example/v1/models"]
    assert "169.254" not in response.text


def test_discover_timeout_and_size_limits_are_bounded() -> None:
    assert providers.DISCOVERY_TIMEOUT_S <= 30
    assert providers.DISCOVERY_MAX_BYTES <= 4 * 1024 * 1024
    assert providers.DISCOVERY_MAX_ITEMS <= 1000


def test_discovery_has_no_environment_provider_leak(client: TestClient) -> None:
    async def run() -> list[AiProvider]:
        async with SessionLocal() as db:
            return list((await db.scalars(select(AiProvider))).all())

    assert asyncio.run(run()) == []
    response = client.post(f"{BASE}/providers/9999/discover-models", headers=OWNER)
    assert response.status_code == 404
    assert "api.openai.com" not in response.text
