from __future__ import annotations

import re
import unicodedata
from typing import Any

from sympy import Equality, GreaterThan, LessThan, StrictGreaterThan, StrictLessThan, simplify
from sympy.parsing.sympy_parser import (
    convert_equals_signs,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

_TRANSFORMATIONS = standard_transformations + (
    implicit_multiplication_application,
    convert_equals_signs,
)
_ALLOWED_WORDS = {
    "abs",
    "cos",
    "exp",
    "ln",
    "log",
    "max",
    "min",
    "oo",
    "pi",
    "sin",
    "sqrt",
    "tan",
}
_FRACTION_RE = re.compile(r"\\(?:d?frac)\{([^{}]+)\}\{([^{}]+)\}")
_PERCENT_RE = re.compile(r"(-?(?:\d+(?:\.\d+)?|\.\d+))%")


def normalize_answer(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).strip()
    text = text.replace("−", "-").replace("–", "-").replace("—", "-")
    text = text.replace("×", "*").replace("÷", "/").replace("π", "pi")
    text = text.replace("≥", ">=").replace("≤", "<=")
    text = text.replace("\\geq", ">=").replace("\\leq", "<=")
    text = text.replace("\\ge", ">=").replace("\\le", "<=")
    text = text.replace("\\times", "*").replace("\\cdot", "*")
    text = _FRACTION_RE.sub(r"((\1)/(\2))", text)
    text = _PERCENT_RE.sub(r"(\1/100)", text)
    text = re.sub(r"\s+", "", text)
    text = text.replace("^", "**")
    if re.fullmatch(r"[a-d]", text, re.IGNORECASE):
        return text.upper()
    return text


def _safe_to_parse(text: str) -> bool:
    if not text or len(text) > 200 or "_" in text or "\\" in text:
        return False
    words = re.findall(r"[A-Za-z]+", text)
    return all(word in _ALLOWED_WORDS or len(word) == 1 for word in words)


def _parse(text: str) -> Any:
    if not _safe_to_parse(text):
        raise ValueError("unsupported answer")
    return parse_expr(text, transformations=_TRANSFORMATIONS, evaluate=True)


def _is_zero(value: Any) -> bool:
    try:
        return bool(simplify(value) == 0)
    except (TypeError, ValueError, ArithmeticError):
        return False


def _relation_parts(value: Any) -> tuple[str, Any] | None:
    if isinstance(value, Equality):
        return "=", value.lhs - value.rhs
    if isinstance(value, GreaterThan):
        return ">=", value.lhs - value.rhs
    if isinstance(value, StrictGreaterThan):
        return ">", value.lhs - value.rhs
    if isinstance(value, LessThan):
        return ">=", value.rhs - value.lhs
    if isinstance(value, StrictLessThan):
        return ">", value.rhs - value.lhs
    return None


def _parsed_equivalent(expected: Any, actual: Any) -> bool:
    if isinstance(expected, (tuple, list)) and isinstance(actual, (tuple, list)):
        return len(expected) == len(actual) and all(
            _parsed_equivalent(left, right) for left, right in zip(expected, actual, strict=True)
        )
    expected_relation = _relation_parts(expected)
    actual_relation = _relation_parts(actual)
    if expected_relation is not None or actual_relation is not None:
        if expected_relation is None or actual_relation is None:
            return False
        expected_op, expected_diff = expected_relation
        actual_op, actual_diff = actual_relation
        if expected_op != actual_op:
            return False
        try:
            ratio = simplify(expected_diff / actual_diff)
        except (TypeError, ValueError, ArithmeticError):
            return False
        if expected_op == "=":
            return bool(ratio.is_number and ratio.is_zero is False)
        return bool(ratio.is_number and ratio.is_positive is True)
    return _is_zero(expected - actual)


def answers_equivalent(expected: object, actual: object) -> bool:
    expected_text = normalize_answer(expected)
    actual_text = normalize_answer(actual)
    if not expected_text or not actual_text:
        return False
    if expected_text == actual_text:
        return True
    try:
        expected_value = _parse(expected_text)
        actual_value = _parse(actual_text)
        return bool(_parsed_equivalent(expected_value, actual_value))
    except (TypeError, ValueError, SyntaxError, ArithmeticError, AttributeError):
        return False
