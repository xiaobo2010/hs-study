from __future__ import annotations

import ast
import math
import re
from typing import Any

MAX_VARIABLES = 8
MAX_VARIABLE_ABS = 1_000_000.0
MAX_RESULT_ABS = 1e100
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
FUNCTIONS = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "abs": abs,
    "sqrt": math.sqrt,
    "ln": math.log,
    "log": math.log10,
    "exp": math.exp,
    "floor": math.floor,
    "ceil": math.ceil,
    "round": round,
}
CONSTANTS = {"pi": math.pi, "e": math.e}
RESERVED = frozenset(FUNCTIONS) | frozenset(CONSTANTS)


def _bounded(value: float) -> float:
    if not math.isfinite(value) or abs(value) > MAX_RESULT_ABS:
        raise ValueError("math_result_out_of_range")
    return 0.0 if value == 0 else float(value)


def _variables(raw: dict[str, float]) -> dict[str, float]:
    if len(raw) > MAX_VARIABLES:
        raise ValueError("math_too_many_variables")
    values: dict[str, float] = {}
    for name, value in raw.items():
        if not isinstance(name, str) or not IDENTIFIER.fullmatch(name) or name in RESERVED:
            raise ValueError("math_invalid_variable")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("math_invalid_variable")
        number = float(value)
        if not math.isfinite(number) or abs(number) > MAX_VARIABLE_ABS:
            raise ValueError("math_invalid_variable")
        values[name] = number
    return values


def _call(name: str, argument: float) -> float:
    if name == "sqrt" and argument < 0:
        raise ValueError("math_domain_error")
    if name in {"ln", "log"} and argument <= 0:
        raise ValueError("math_domain_error")
    if name in {"asin", "acos"} and not -1 <= argument <= 1:
        raise ValueError("math_domain_error")
    try:
        result = FUNCTIONS[name](argument)
    except (OverflowError, ValueError):
        raise ValueError("math_domain_error") from None
    return _bounded(float(result))


def _evaluate(node: ast.AST, variables: dict[str, float]) -> float:
    if isinstance(node, ast.Constant):
        return _bounded(float(node.value))
    if isinstance(node, ast.Name):
        if node.id in variables:
            return variables[node.id]
        if node.id in CONSTANTS:
            return CONSTANTS[node.id]
        raise ValueError("math_unknown_variable")
    if isinstance(node, ast.UnaryOp):
        operand = _evaluate(node.operand, variables)
        if isinstance(node.op, ast.USub):
            return _bounded(-operand)
        if isinstance(node.op, ast.UAdd):
            return operand
        raise ValueError("invalid_expression")
    if isinstance(node, ast.BinOp):
        left = _evaluate(node.left, variables)
        right = _evaluate(node.right, variables)
        try:
            if isinstance(node.op, ast.Add):
                result = left + right
            elif isinstance(node.op, ast.Sub):
                result = left - right
            elif isinstance(node.op, ast.Mult):
                result = left * right
            elif isinstance(node.op, ast.Div):
                if right == 0:
                    raise ValueError("math_division_by_zero")
                result = left / right
            elif isinstance(node.op, ast.Pow):
                if abs(right) > 100 and abs(left) > 1:
                    raise ValueError("math_result_out_of_range")
                result = math.pow(left, right)
            else:
                raise ValueError("invalid_expression")
        except OverflowError:
            raise ValueError("math_result_out_of_range") from None
        except ZeroDivisionError:
            raise ValueError("math_division_by_zero") from None
        return _bounded(float(result))
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
            raise ValueError("invalid_expression_call")
        if len(node.args) != 1 or node.keywords:
            raise ValueError("invalid_expression_call")
        return _call(node.func.id, _evaluate(node.args[0], variables))
    raise ValueError("invalid_expression")


def _parse(expression: str, variable_names: set[str]) -> ast.Expression:
    from app.services.coach_tools import validate_expression

    checked = validate_expression(expression, variable_names)
    return ast.parse(checked.replace("^", "**"), mode="eval")


def calculate_math(
    expression: str,
    *,
    variables: dict[str, float] | None = None,
    compare_to: str | None = None,
    tolerance: float = 1e-9,
) -> dict[str, Any]:
    values = _variables(variables or {})
    tree = _parse(expression, set(values))
    other = _parse(compare_to, set(values)) if compare_to is not None else None
    if not math.isfinite(tolerance) or not 0 <= tolerance <= 1e-3:
        raise ValueError("math_invalid_tolerance")
    left = _evaluate(tree.body, values)
    if other is None:
        return {
            "mode": "evaluate",
            "expression": expression.strip(),
            "variables": values,
            "result": left,
            "approximate": True,
            "note": "结果为有界浮点数值近似，不是符号证明。",
        }
    right = _evaluate(other.body, values)
    difference = abs(left - right)
    scale = max(1.0, abs(left), abs(right))
    allow = max(tolerance, tolerance * scale)
    return {
        "mode": "numeric_comparison",
        "expression": expression.strip(),
        "compareTo": compare_to.strip() if compare_to else "",
        "variables": values,
        "left": left,
        "right": right,
        "difference": _bounded(difference),
        "equal": difference <= allow,
        "tolerance": allow,
        "approximate": True,
        "note": "仅比较指定代入点的数值，不等价于符号恒等证明。",
    }
