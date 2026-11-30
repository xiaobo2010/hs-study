import asyncio
import json
import math

import pytest
from sqlalchemy import select

from app.core.deps import CurrentUser
from app.db.engine import SessionLocal
from app.models import User
from app.services.coach_math import calculate_math
from app.services.coach_tools import ToolState, execute_tool, tool_schemas
from tests.conftest import auth_headers


def run(coro):
    return asyncio.run(coro)


def test_numeric_evaluation_and_bounded_variable_substitution():
    result = calculate_math("sin(pi/2)")
    assert result["mode"] == "evaluate"
    assert result["approximate"] is True
    assert math.isclose(result["result"], 1.0, rel_tol=0, abs_tol=1e-12)

    substituted = calculate_math("x^2+2*x", variables={"x": 3})
    assert substituted["result"] == 15.0
    assert substituted["variables"] == {"x": 3.0}

    many = calculate_math("a*b+c", variables={"a": 2, "b": 3, "c": 4})
    assert many["result"] == 10.0
    with pytest.raises(ValueError, match="invalid_expression_name"):
        calculate_math("y+1")

    assert calculate_math("2**10")["result"] == 1024.0


def test_numeric_comparison_is_explicitly_approximate():
    equal = calculate_math("2^10", compare_to="1024")
    assert equal["mode"] == "numeric_comparison"
    assert equal["equal"] is True
    assert equal["approximate"] is True

    different = calculate_math("2^10", compare_to="1025")
    assert different["equal"] is False

    substituted = calculate_math("x^2", compare_to="9", variables={"x": 3})
    assert substituted["equal"] is True

    near = calculate_math("0.1+0.2", compare_to="0.3", tolerance=1e-9)
    assert near["equal"] is True


@pytest.mark.parametrize(
    "expression, variables",
    [
        ("1/0", {}),
        ("sqrt(-1)", {}),
        ("ln(0)", {}),
        ("x+1", {}),
        ("10^101", {}),
        ("999999^100", {}),
    ],
)
def test_math_rejects_invalid_or_unbounded_operations(expression, variables):
    with pytest.raises(ValueError):
        calculate_math(expression, variables=variables)


def test_math_rejects_too_many_or_reserved_variables():
    with pytest.raises(ValueError, match="math_too_many_variables"):
        calculate_math("x", variables={f"v{i}": 1 for i in range(9)})
    with pytest.raises(ValueError, match="math_invalid_variable"):
        calculate_math("pi", variables={"pi": 3})
    with pytest.raises(ValueError, match="math_invalid_variable"):
        calculate_math("x", variables={"bad-name": 1})
    with pytest.raises(ValueError, match="math_invalid_variable"):
        calculate_math("x", variables={"x": float("inf")})


def test_math_reuses_ast_allowlist_not_eval():
    with pytest.raises(ValueError):
        calculate_math("__import__('os').system('id')")
    with pytest.raises(ValueError):
        calculate_math("open('x')")
    with pytest.raises(ValueError):
        calculate_math("x.__class__")


def test_calculate_math_tool_schema_and_executor_are_strict(client):
    schemas = {entry["function"]["name"]: entry for entry in tool_schemas(True, True)}
    schema = schemas["calculate_math"]["function"]["parameters"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"expression"}
    assert schema["properties"]["variables"]["type"] == "object"
    assert schema["properties"]["tolerance"]["maximum"] == 0.001

    client.get("/api/v1/coach/sessions", headers=auth_headers())

    async def check():
        async with SessionLocal() as db:
            user = (await db.scalars(select(User))).one()
            context = CurrentUser(
                id=user.id,
                authentik_uid=user.authentik_uid,
                username=user.username,
                email=None,
                name=None,
                role=user.role,
                plan=user.plan,
            )
            result = await execute_tool(
                db, context, "calculate_math",
                json.dumps({"expression": "x^2", "variables": {"x": 4}}),
                use_memory=False, request_id="r", call_id="c1", state=ToolState(),
            )
            assert result["result"] == 16.0

            with pytest.raises(ValueError):
                await execute_tool(
                    db, context, "calculate_math",
                    json.dumps({"expression": "1", "userId": 2}),
                    use_memory=False, request_id="r", call_id="c2", state=ToolState(),
                )
            with pytest.raises(ValueError):
                await execute_tool(
                    db, context, "calculate_math",
                    json.dumps({"expression": "1", "tolerance": 1}),
                    use_memory=False, request_id="r", call_id="c3", state=ToolState(),
                )

    run(check())
