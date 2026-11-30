import asyncio
import json

from sqlalchemy import select

from app.ai import providers, quota, registry
from app.ai.providers import UpstreamError
from app.db.engine import SessionLocal
from app.models.ai import AiQuota, AiUsageLog
from tests.conftest import auth_headers

PLOT_STATE = {
    "functions": [{"expression": "sin(x)", "color": "#876044", "visible": True}],
    "xRange": [-6.28, 6.28],
    "yRange": [-2, 2],
}
CALC_STATE = {"expression": "sin(30)", "angleMode": "deg"}


def answer_payload(mode: str, answer: str = "建议把函数改成余弦。") -> dict:
    if mode == "plot":
        proposal = {
            "functions": [
                {"expression": "sin(x)", "color": "#876044", "visible": True},
                {"expression": "cos(x)", "color": "#326d76", "visible": True},
            ],
            "xRange": [-6.28, 6.28],
            "yRange": [-2, 2],
        }
    else:
        proposal = {"expression": "cos(60)", "angleMode": "rad"}
    return {"answer": answer, "proposal": proposal}


def fake_completion(captured, mode="plot", answer="建议把函数改成余弦。"):
    async def completion(payload, invocation=None):
        captured.append(payload)
        content = json.dumps(answer_payload(mode, answer), ensure_ascii=False)
        return {
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 300, "completion_tokens": 120, "total_tokens": 420},
        }

    return completion


def ask(client, body, headers=None, idempotency_key=None):
    request_headers = dict(headers or auth_headers())
    if idempotency_key:
        request_headers["Idempotency-Key"] = idempotency_key
    return client.post("/api/v1/math/lab/ask", headers=request_headers, json=body)


def fetch_usage():
    async def run():
        async with SessionLocal() as db:
            logs = list((await db.scalars(select(AiUsageLog))).all())
            quotas = list((await db.scalars(select(AiQuota))).all())
        return logs, quotas

    return asyncio.run(run())


def test_plot_success_uses_state_and_returns_structured_proposal(client, monkeypatch):
    captured = []
    monkeypatch.setattr(providers, "chat_completion", fake_completion(captured))
    response = ask(
        client,
        {"mode": "plot", "question": "帮我加一条余弦曲线", "state": PLOT_STATE},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"].startswith("建议")
    assert [fn["expression"] for fn in body["proposal"]["functions"]] == ["sin(x)", "cos(x)"]
    assert body["proposal"]["xRange"] == [-6.28, 6.28]
    assert body["proposal"]["functions"][0]["color"] == "#876044"

    assert len(captured) == 1
    user_message = json.loads(captured[0]["messages"][1]["content"])
    assert user_message["mode"] == "plot"
    assert user_message["question"] == "帮我加一条余弦曲线"
    assert user_message["state"]["xRange"] == [-6.28, 6.28]
    assert user_message["state"]["functions"][0]["expression"] == "sin(x)"

    logs, _ = fetch_usage()
    assert len(logs) == 1
    assert logs[0].endpoint == "math.lab.ask"
    assert logs[0].status == "success"
    assert logs[0].units > 0


def test_calculator_success_round_trips_angle_mode(client, monkeypatch):
    captured = []
    monkeypatch.setattr(providers, "chat_completion", fake_completion(captured, mode="calculator"))
    response = ask(
        client,
        {"mode": "calculator", "question": "结果对吗", "state": CALC_STATE},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["proposal"] == {"expression": "cos(60)", "angleMode": "rad"}
    user_message = json.loads(captured[0]["messages"][1]["content"])
    assert user_message["state"] == CALC_STATE


def test_upstream_failure_does_not_consume_quota(client, monkeypatch):
    async def failing(payload, invocation=None):
        raise UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)

    monkeypatch.setattr(providers, "chat_completion", failing)
    response = ask(
        client,
        {"mode": "plot", "question": "帮我画图", "state": PLOT_STATE},
    )
    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "AI_UPSTREAM_UNAVAILABLE"

    snapshot = client.get("/api/v1/ai/quota", headers=auth_headers()).json()
    assert snapshot["fuel"]["used"] == 0
    logs, quotas = fetch_usage()
    assert len(logs) == 1
    assert logs[0].status == "error"
    assert logs[0].units == 0
    assert all(row.used == 0 for row in quotas)


def test_invalid_ai_response_is_rejected_without_charge(client, monkeypatch):
    async def greedy(payload, invocation=None):
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "answer": "试试这样",
                                "proposal": {
                                    "functions": [
                                        {"expression": "sin(x)", "color": "#876044", "visible": True}
                                    ],
                                    "xRange": [5, 5],
                                    "yRange": [-2, 2],
                                },
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        }

    monkeypatch.setattr(providers, "chat_completion", greedy)
    response = ask(
        client,
        {"mode": "plot", "question": "帮我画图", "state": PLOT_STATE},
    )
    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "math_lab_bad_response"

    snapshot = client.get("/api/v1/ai/quota", headers=auth_headers()).json()
    assert snapshot["fuel"]["used"] == 0
    logs, _ = fetch_usage()
    assert logs[0].status == "error"
    assert logs[0].units == 0


INVALID_STATES = [
    {
        "mode": "plot",
        "question": "执行代码",
        "state": {
            "functions": [{"expression": "eval(1)", "visible": True}],
            "xRange": [-1, 1],
            "yRange": [-1, 1],
        },
    },
    {
        "mode": "plot",
        "question": "范围不对",
        "state": {
            "functions": [{"expression": "x", "visible": True}],
            "xRange": [5, 5],
            "yRange": [-1, 1],
        },
    },
    {
        "mode": "plot",
        "question": "范围过大",
        "state": {
            "functions": [{"expression": "x", "visible": True}],
            "xRange": [-10000000, 10000000],
            "yRange": [-1, 1],
        },
    },
    {
        "mode": "calculator",
        "question": "带变量",
        "state": {"expression": "x + sin(1)", "angleMode": "deg"},
    },
    {
        "mode": "calculator",
        "question": "非法角度模式",
        "state": {"expression": "sin(30)", "angleMode": "degree"},
    },
    {
        "mode": "calculator",
        "question": "缺运算符",
        "state": {"expression": "1 2", "angleMode": "rad"},
    },
    {
        "mode": "calculator",
        "question": "空参数",
        "state": {"expression": "sin()", "angleMode": "rad"},
    },
    {
        "mode": "plot",
        "question": "缺运算符",
        "state": {
            "functions": [{"expression": "1 2", "visible": True}],
            "xRange": [-1, 1],
            "yRange": [-1, 1],
        },
    },
    {
        "mode": "plot",
        "question": "空参数",
        "state": {
            "functions": [{"expression": "sin()", "visible": True}],
            "xRange": [-1, 1],
            "yRange": [-1, 1],
        },
    },
]


def test_invalid_state_rejected_before_provider(client, monkeypatch):
    called = []

    async def completion(payload, invocation=None):
        called.append(payload)
        return {"choices": [{"message": {"content": "{}"}}]}

    monkeypatch.setattr(providers, "chat_completion", completion)
    for index, invalid_body in enumerate(INVALID_STATES):
        response = ask(client, invalid_body)
        assert response.status_code == 422, (index, response.text)
        assert response.json()["error"]["code"] in {
            "math_lab_invalid_state",
            "validation_error",
        }, index
    assert called == []


def test_request_cannot_reference_other_resources(client, monkeypatch):
    called = []

    async def completion(payload, invocation=None):
        called.append(payload)
        return {"choices": [{"message": {"content": "{}"}}]}

    monkeypatch.setattr(providers, "chat_completion", completion)
    response = ask(
        client,
        {
            "mode": "plot",
            "question": "读别人资料",
            "resourceId": 42,
            "state": PLOT_STATE,
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert called == []


def test_explanation_only_and_bad_proposal(client, monkeypatch):
    async def explanation(payload, invocation=None):
        return {
            "choices": [
                {"message": {"content": json.dumps({"answer": "这个函数是奇函数。"}, ensure_ascii=False)}}
            ]
        }

    monkeypatch.setattr(providers, "chat_completion", explanation)
    response = ask(
        client,
        {"mode": "plot", "question": "为什么是奇函数", "state": PLOT_STATE},
    )
    assert response.status_code == 200, response.text
    assert response.json()["answer"] == "这个函数是奇函数。"
    assert response.json()["proposal"] is None

    async def bad(payload, invocation=None):
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "answer": "试试",
                                "proposal": {"expression": "x+1", "angleMode": "rad"},
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }

    monkeypatch.setattr(providers, "chat_completion", bad)
    rejected = ask(
        client,
        {"mode": "calculator", "question": "帮我", "state": CALC_STATE},
    )
    assert rejected.status_code == 502
    assert rejected.json()["error"]["code"] == "math_lab_bad_response"


def test_idempotency_scope_conflict_and_replay_after_quota(client, monkeypatch):
    captured = []
    other = auth_headers(uid="uid-other", username="other")

    async def completion(payload, invocation=None):
        captured.append(payload)
        question = json.loads(payload["messages"][1]["content"])["question"]
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            answer_payload("calculator", answer=f"回答：{question}"),
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }

    monkeypatch.setattr(providers, "chat_completion", completion)
    body = {"mode": "calculator", "question": "已经付费的问题", "state": CALC_STATE}
    first = ask(client, body, idempotency_key="replay-key")
    replay = ask(client, body, idempotency_key="replay-key")
    assert first.status_code == 200 and replay.status_code == 200
    assert first.json() == replay.json()
    assert len(captured) == 1

    conflict = ask(
        client,
        {"mode": "calculator", "question": "换个问题", "state": CALC_STATE},
        idempotency_key="replay-key",
    )
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"
    assert len(captured) == 1

    scoped = ask(
        client,
        {"mode": "calculator", "question": "学生乙", "state": CALC_STATE},
        headers=other,
        idempotency_key="replay-key",
    )
    assert scoped.status_code == 200
    assert scoped.json()["answer"] == "回答：学生乙"
    assert len(captured) == 2

    async def denied(db, user_id, plan, amount=1):
        return False, 0, 0

    monkeypatch.setattr(quota, "peek", denied)
    after_quota = ask(client, body, idempotency_key="replay-key")
    assert after_quota.status_code == 200, after_quota.text
    assert after_quota.json() == first.json()
    assert len(captured) == 2


def test_model_and_quota_gates_block_before_provider(client, monkeypatch):
    called = []

    async def completion(payload, invocation=None):
        called.append(payload)
        return {"choices": [{"message": {"content": "{}"}}]}

    async def not_allowed(db, name):
        return False

    async def allowed(db, name):
        return True

    async def requires_owner(db, name):
        return "owner"

    async def no_plan(db, name):
        return None

    async def denied(db, user_id, plan, amount=1):
        return False, 0, 0

    monkeypatch.setattr(providers, "chat_completion", completion)
    body = {"mode": "calculator", "question": "1+1", "state": CALC_STATE}

    monkeypatch.setattr(registry, "model_allowed", not_allowed)
    blocked_model = ask(client, body)
    assert blocked_model.status_code == 400
    assert blocked_model.json()["error"]["code"] == "AI_MODEL_NOT_ALLOWED"

    monkeypatch.setattr(registry, "model_allowed", allowed)
    monkeypatch.setattr(registry, "model_min_plan", requires_owner)
    blocked_plan = ask(client, body)
    assert blocked_plan.status_code == 403
    assert blocked_plan.json()["error"]["code"] == "plan_required"

    monkeypatch.setattr(registry, "model_min_plan", no_plan)
    monkeypatch.setattr(quota, "peek", denied)
    blocked_quota = ask(client, body)
    assert blocked_quota.status_code == 429
    assert blocked_quota.json()["error"]["code"] == "AI_QUOTA_EXCEEDED"

    assert called == []
