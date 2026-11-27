import asyncio

from sqlalchemy import update

from app.db.engine import SessionLocal
from app.models.ai import AiModel


def _seed(rows: list[dict]) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            await db.execute(update(AiModel).values(enabled=False))
            for row in rows:
                db.add(AiModel(rate=1, **row))
            await db.commit()

    asyncio.run(run())


def test_plans_models_come_from_registry(client):
    _seed(
        [
            {"name": "registry-free"},
            {"name": "registry-premium", "min_plan": "premium"},
            {"name": "registry-ultra", "min_plan": "ultra"},
            {"name": "registry-owner", "min_plan": "owner"},
            {"name": "registry-disabled", "enabled": False},
        ]
    )

    response = client.get("/api/v1/account/plans")
    assert response.status_code == 200
    plans = {item["key"]: item for item in response.json()["plans"]}
    assert set(plans) == {"free", "premium", "ultra"}
    assert plans["free"]["models"] == ["registry-free"]
    assert plans["premium"]["models"] == ["registry-free", "registry-premium"]
    assert plans["ultra"]["models"] == [
        "registry-free",
        "registry-premium",
        "registry-ultra",
    ]


def test_plan_view_contract_unchanged(client):
    _seed([{"name": "registry-free"}])

    body = client.get("/api/v1/account/plans").json()
    for plan in body["plans"]:
        assert set(plan) == {
            "key",
            "monthlyAf",
            "dailyAf",
            "storageMb",
            "maxUploadMb",
            "memoryLimit",
            "rateMultiplier",
            "models",
        }
