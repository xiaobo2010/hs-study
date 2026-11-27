from __future__ import annotations

import re
import unicodedata
from typing import Any, NamedTuple

from sympy import (
    Equality,
    GreaterThan,
    LessThan,
    StrictGreaterThan,
    StrictLessThan,
    Symbol,
    oo,
    simplify,
)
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
_PERCENT_RE = re.compile(r"(-?(?:\d+(?:\.\d+)?|\.\d+))\s*%")
_MEMBERSHIP_RE = re.compile(r"^[A-Za-z](?:_[A-Za-z0-9]+)?∈")
_MULTI_BLANK_HINT_RE = re.compile(r"[;；]")
_MAX_LENGTH = 200
_FORBIDDEN_CHARS = frozenset("`'\"#$&;:?@|~!%")
_UNPARSED = object()
_UNSET = object()


class _Interval(NamedTuple):
    lower: Any
    upper: Any
    lower_closed: bool
    upper_closed: bool
    variable: str | None = None
    ambiguous: bool = False


class _SetValue(NamedTuple):
    items: tuple[Any, ...]


def _read_latex_group(text: str, start: int) -> tuple[str | None, int]:
    if start >= len(text) or text[start] != "{":
        return None, start
    depth = 0
    for index in range(start, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1 : index], index + 1
    return None, start


def _read_latex_arg(text: str, start: int) -> tuple[str | None, int]:
    length = len(text)
    index = start
    while index < length and text[index].isspace():
        index += 1
    if index >= length:
        return None, start
    char = text[index]
    if char == "{":
        return _read_latex_group(text, index)
    if char == "(":
        depth = 0
        for cursor in range(index, length):
            if text[cursor] == "(":
                depth += 1
            elif text[cursor] == ")":
                depth -= 1
                if depth == 0:
                    return text[index : cursor + 1], cursor + 1
        return None, start
    if char == "\\":
        cursor = index + 1
        while cursor < length and text[cursor].isalpha():
            cursor += 1
        command = text[index:cursor]
        if command == "\\sqrt":
            after = cursor
            if after < length and text[after] == "[":
                closing = text.find("]", after)
                if closing == -1:
                    return None, start
                after = closing + 1
            argument, after = _read_latex_arg(text, after)
            if argument is None:
                return None, start
            return text[index:after], after
        if cursor < length and text[cursor] == "{":
            argument, after = _read_latex_group(text, cursor)
            if argument is None:
                return None, start
            return text[index:after], after
        return text[index:cursor], cursor
    return char, index + 1


def _replace_latex_fractions(text: str) -> str:
    result: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        if (
            text.startswith("\\frac", index)
            and (index + 5 >= length or not text[index + 5].isalpha())
        ):
            numerator, after_numerator = _read_latex_arg(text, index + 5)
            if numerator is None:
                result.append(text[index : index + 5])
                index += 5
                continue
            denominator, after_denominator = _read_latex_arg(text, after_numerator)
            if denominator is None:
                result.append(text[index : index + 5])
                index += 5
                continue
            result.append(
                f"(({_replace_latex_fractions(numerator)})"
                f"/({_replace_latex_fractions(denominator)}))"
            )
            index = after_denominator
            continue
        result.append(text[index])
        index += 1
    return "".join(result)


def _replace_latex_roots(text: str) -> str:
    result: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        if text.startswith("\\sqrt", index) and (
            index + 5 >= length or not text[index + 5].isalpha()
        ):
            after = index + 5
            root_index: str | None = None
            if after < length and text[after] == "[":
                closing = text.find("]", after)
                if closing == -1:
                    result.append(text[index])
                    index += 1
                    continue
                root_index = text[after + 1 : closing]
                after = closing + 1
            argument, after = _read_latex_arg(text, after)
            if argument is None:
                result.append(text[index])
                index += 1
                continue
            inner = _replace_latex_roots(_replace_latex_fractions(argument))
            if root_index is None:
                result.append(f"sqrt({inner})")
            else:
                root_value = _replace_latex_roots(_replace_latex_fractions(root_index))
                result.append(f"(({inner})**(1/({root_value})))")
            index = after
            continue
        if text[index] == "√":
            after = index + 1
            root_index = None
            if after < length and text[after] == "[":
                closing = text.find("]", after)
                if closing == -1:
                    result.append(text[index])
                    index += 1
                    continue
                root_index = text[after + 1 : closing]
                after = closing + 1
            argument, after = _read_latex_arg(text, after)
            if argument is None:
                result.append(text[index])
                index += 1
                continue
            inner = _replace_latex_roots(_replace_latex_fractions(argument))
            if root_index is None:
                result.append(f"sqrt({inner})")
            else:
                root_value = _replace_latex_roots(_replace_latex_fractions(root_index))
                result.append(f"(({inner})**(1/({root_value})))")
            index = after
            continue
        result.append(text[index])
        index += 1
    return "".join(result)


def _normalize_latex(text: str) -> str:
    text = (
        text.replace("\\dfrac", "\\frac")
        .replace("\\tfrac", "\\frac")
        .replace("\\cfrac", "\\frac")
    )
    text = _replace_latex_fractions(text)
    text = _replace_latex_roots(text)
    text = text.replace("\\left", "").replace("\\right", "")
    text = text.replace("\\geqslant", ">=").replace("\\geq", ">=").replace("\\ge", ">=")
    text = text.replace("\\leqslant", "<=").replace("\\leq", "<=").replace("\\le", "<=")
    text = text.replace("\\gt", ">").replace("\\lt", "<")
    text = text.replace("\\neq", "!=").replace("\\ne", "!=")
    text = text.replace("\\times", "*").replace("\\cdot", "*").replace("\\ast", "*")
    text = text.replace("\\div", "/")
    text = text.replace("\\infty", "oo")
    text = text.replace("\\pi", "pi")
    text = text.replace("\\in", "∈")
    text = text.replace("\\cup", "∪").replace("\\cap", "∩")
    text = text.replace("\\varnothing", "∅").replace("\\emptyset", "∅")
    text = text.replace("\\{", "{").replace("\\}", "}")
    text = text.replace("\\%", "%")
    text = re.sub(r"\\(?:quad|qquad|[,;!:]| )", "", text)
    text = re.sub(r"_\{([A-Za-z0-9]+)\}", r"_\1", text)
    return text


def normalize_answer(value: object) -> str:
    try:
        text = unicodedata.normalize(
            "NFKC", str(value if value is not None else "")
        ).strip()
    except Exception:
        return ""
    text = (
        text.replace("−", "-")
        .replace("–", "-")
        .replace("—", "-")
        .replace("×", "*")
        .replace("÷", "/")
        .replace("π", "pi")
        .replace("≥", ">=")
        .replace("≤", "<=")
        .replace("≠", "!=")
        .replace("∞", "oo")
    )
    text = _normalize_latex(text)
    text = _PERCENT_RE.sub(r"(\1/100)", text)
    text = re.sub(r"\s+", "", text)
    text = text.replace("^", "**")
    text = re.sub(r"\*\*\{([^{}]*)\}", r"**(\1)", text)
    if re.fullmatch(r"[a-d]", text, re.IGNORECASE):
        return text.upper()
    return text


def _safe_to_parse(text: str) -> bool:
    if not text or len(text) > _MAX_LENGTH:
        return False
    if "\\" in text or "__" in text:
        return False
    if any(char in _FORBIDDEN_CHARS for char in text):
        return False
    if text.count("(") != text.count(")") or "[" in text or "]" in text:
        return False
    if text.count("{") != text.count("}"):
        return False
    without_decimals = re.sub(r"\d+\.\d*|\.\d+", "", text)
    if "." in without_decimals:
        return False
    words = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text)
    for word in words:
        if "_" in word:
            parts = word.split("_")
            if not all(part.isdigit() or len(part) == 1 for part in parts):
                return False
            continue
        if len(word) == 1 or word in _ALLOWED_WORDS:
            continue
        return False
    if "_" in text and not words:
        return False
    return True


def _parse(text: str) -> Any:
    if not _safe_to_parse(text):
        raise ValueError("unsupported answer")
    expression = text.replace("{", "(").replace("}", ")")
    return parse_expr(expression, transformations=_TRANSFORMATIONS, evaluate=True)


def _try_parse(text: str) -> Any:
    try:
        return _parse(text)
    except Exception:
        return _UNPARSED


def _parse_bound(text: str) -> Any | None:
    text = text.strip()
    if text in {"oo", "+oo"}:
        return oo
    if text == "-oo":
        return -oo
    value = _try_parse(text)
    return None if value is _UNPARSED else value


def _split_top_level(text: str, separator: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(text):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        elif depth == 0 and char == separator:
            parts.append(text[start:index])
            start = index + 1
    parts.append(text[start:])
    return parts


def _strip_membership_prefix(text: str) -> tuple[bool, str]:
    match = _MEMBERSHIP_RE.match(text)
    if match is None:
        return False, text
    return True, text[match.end() :]


def _looks_like_interval_notation(text: str) -> bool:
    return len(text) >= 2 and text[0] in "[(" and text[-1] in "])"


def _looks_like_set_notation(text: str) -> bool:
    return len(text) >= 2 and text[0] == "{" and text[-1] == "}"


def _dedupe_values(values: list[Any]) -> tuple[Any, ...]:
    unique: list[Any] = []
    for value in values:
        if not any(_values_equivalent(value, existing) for existing in unique):
            unique.append(value)
    return tuple(unique)


def _try_parse_set(text: str) -> _SetValue | None:
    text = text.strip()
    if text in {"∅", "{}"}:
        return _SetValue(())
    parts = _split_top_level(text, "∪")
    if len(parts) > 1:
        combined: list[Any] = []
        for part in parts:
            value = _try_parse_set(part)
            if value is None:
                return None
            combined.extend(value.items)
        return _SetValue(_dedupe_values(combined))
    parts = _split_top_level(text, "∩")
    if len(parts) > 1:
        intersection = _try_parse_set(parts[0])
        if intersection is None:
            return None
        for part in parts[1:]:
            value = _try_parse_set(part)
            if value is None:
                return None
            intersection = _SetValue(
                tuple(
                    item
                    for item in intersection.items
                    if any(
                        _values_equivalent(item, candidate)
                        for candidate in value.items
                    )
                )
            )
        return intersection
    if not (text.startswith("{") and text.endswith("}")):
        return None
    inner = text[1:-1]
    if not inner.strip():
        return _SetValue(())
    if any(char in inner for char in "|:"):
        return None
    if "∈" in inner:
        return None
    elements = _split_top_level(inner, ",")
    if len(elements) > 1 and not elements[-1].strip():
        elements = elements[:-1]
    if any(not element.strip() for element in elements):
        return None
    parsed: list[Any] = []
    for element in elements:
        nested = _try_parse_set(element.strip())
        if nested is not None:
            parsed.append(nested)
            continue
        value = _try_parse(element.strip())
        if (
            value is _UNPARSED
            or getattr(value, "is_Boolean", False)
            or isinstance(
                value,
                (Equality, GreaterThan, LessThan, StrictGreaterThan, StrictLessThan),
            )
        ):
            return None
        parsed.append(value)
    return _SetValue(_dedupe_values(parsed))


def _sets_equivalent(left: _SetValue, right: _SetValue) -> bool:
    if len(left.items) != len(right.items):
        return False
    remaining = list(right.items)
    for item in left.items:
        for index, candidate in enumerate(remaining):
            if _values_equivalent(item, candidate):
                remaining.pop(index)
                break
        else:
            return False
    return True


def _is_variable(text: str) -> bool:
    return re.fullmatch(r"[A-Za-z](?:_[A-Za-z0-9]+)?", text) is not None


def _split_inequality(text: str) -> tuple[list[str], list[str]] | None:
    parts: list[str] = []
    operators: list[str] = []
    depth = 0
    start = 0
    index = 0
    while index < len(text):
        char = text[index]
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        elif depth == 0 and char in "<>":
            operator = char
            end = index + 1
            if index + 1 < len(text) and text[index + 1] == "=":
                operator += "="
                end = index + 2
            parts.append(text[start:index])
            operators.append(operator)
            index = end
            start = index
            continue
        elif depth == 0 and char == "=":
            return None
        index += 1
    if not operators:
        return None
    parts.append(text[start:])
    if any(not part for part in parts):
        return None
    return parts, operators


def _interval_valid(
    lower: Any,
    upper: Any,
    lower_closed: bool,
    upper_closed: bool,
    ambiguous: bool,
) -> bool:
    if lower is oo or upper is -oo:
        return False
    if lower is -oo or upper is oo:
        return True
    try:
        difference = simplify(upper - lower)
        if difference.is_number:
            if difference.is_positive:
                return True
            if difference.is_zero:
                return not ambiguous and lower_closed and upper_closed
            return False
    except (TypeError, ValueError, ArithmeticError, AttributeError):
        return False
    return True


def _make_interval(
    lower: Any,
    upper: Any,
    lower_closed: bool,
    upper_closed: bool,
    variable: str | None = None,
    ambiguous: bool = False,
) -> _Interval | None:
    if lower is -oo:
        lower_closed = False
    if upper is oo:
        upper_closed = False
    if not _interval_valid(lower, upper, lower_closed, upper_closed, ambiguous):
        return None
    return _Interval(lower, upper, lower_closed, upper_closed, variable, ambiguous)


def _interval_from_inequality(text: str) -> _Interval | None:
    split = _split_inequality(text)
    if split is None:
        return None
    parts, operators = split
    if len(operators) == 1:
        if len(parts) != 2:
            return None
        left, right = parts
        if _is_variable(left):
            bound = _parse_bound(right)
            if bound is None:
                return None
            operator = operators[0]
            if operator in {"<", "<="}:
                return _make_interval(-oo, bound, False, operator == "<=", left)
            return _make_interval(bound, oo, operator == ">=", False, left)
        if _is_variable(right):
            bound = _parse_bound(left)
            if bound is None:
                return None
            operator = operators[0]
            if operator in {"<", "<="}:
                return _make_interval(bound, oo, operator == "<=", False, right)
            return _make_interval(-oo, bound, False, operator == ">=", right)
        return None
    if len(operators) == 2:
        if len(parts) != 3:
            return None
        left, middle, right = parts
        if not _is_variable(middle):
            return None
        first, second = operators
        if first in {"<", "<="} and second in {"<", "<="}:
            lower = _parse_bound(left)
            upper = _parse_bound(right)
            if lower is None or upper is None:
                return None
            return _make_interval(lower, upper, first == "<=", second == "<=", middle)
        if first in {">", ">="} and second in {">", ">="}:
            lower = _parse_bound(right)
            upper = _parse_bound(left)
            if lower is None or upper is None:
                return None
            return _make_interval(lower, upper, second == ">=", first == ">=", middle)
    return None


def _parse_interval(text: str, *, membership: bool = False) -> _Interval | None:
    if not text:
        return None
    if _looks_like_interval_notation(text):
        lower_closed = text[0] == "["
        upper_closed = text[-1] == "]"
        parts = _split_top_level(text[1:-1], ",")
        if len(parts) != 2:
            return None
        lower_text, upper_text = (part.strip() for part in parts)
        if not lower_text or not upper_text:
            return None
        lower = _parse_bound(lower_text)
        upper = _parse_bound(upper_text)
        if lower is None or upper is None:
            return None
        ambiguous = (
            not membership
            and text[0] == "("
            and text[-1] == ")"
            and lower is not oo
            and lower is not -oo
            and upper is not oo
            and upper is not -oo
        )
        return _make_interval(
            lower, upper, lower_closed, upper_closed, None, ambiguous
        )
    return _interval_from_inequality(text)


def _bound_equivalent(left: Any, right: Any) -> bool:
    if left is oo or left is -oo or right is oo or right is -oo:
        return left is right
    return _is_zero(left - right)


def _intervals_equivalent(left: _Interval, right: _Interval) -> bool:
    if (
        left.variable is not None
        and right.variable is not None
        and left.variable != right.variable
    ):
        return False
    return (
        left.lower_closed == right.lower_closed
        and left.upper_closed == right.upper_closed
        and _bound_equivalent(left.lower, right.lower)
        and _bound_equivalent(left.upper, right.upper)
    )


def _is_zero(value: Any) -> bool:
    try:
        return bool(simplify(value) == 0)
    except (TypeError, ValueError, ArithmeticError, AttributeError):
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


def _equation_value(value: Equality) -> Any:
    for symbol, other in ((value.lhs, value.rhs), (value.rhs, value.lhs)):
        if not isinstance(symbol, Symbol) or isinstance(other, Symbol):
            continue
        try:
            if symbol not in other.free_symbols:
                return other
        except AttributeError:
            continue
    return _UNSET


def _parsed_equivalent(expected: Any, actual: Any) -> bool:
    if isinstance(expected, (tuple, list)) and isinstance(actual, (tuple, list)):
        return len(expected) == len(actual) and all(
            _parsed_equivalent(left, right)
            for left, right in zip(expected, actual, strict=True)
        )
    expected_equation = isinstance(expected, Equality)
    actual_equation = isinstance(actual, Equality)
    if expected_equation != actual_equation:
        equation = expected if expected_equation else actual
        other = actual if expected_equation else expected
        stripped = _equation_value(equation)
        if stripped is not _UNSET:
            return _parsed_equivalent(stripped, other)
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


def _values_equivalent(expected: Any, actual: Any) -> bool:
    if isinstance(expected, _SetValue) or isinstance(actual, _SetValue):
        if isinstance(expected, _SetValue) and isinstance(actual, _SetValue):
            return _sets_equivalent(expected, actual)
        return False
    if isinstance(expected, _Interval) or isinstance(actual, _Interval):
        if isinstance(expected, _Interval) and isinstance(actual, _Interval):
            if expected.ambiguous and actual.ambiguous:
                return False
            return _intervals_equivalent(expected, actual)
        return False
    return _parsed_equivalent(expected, actual)


def _answers_equivalent_text(expected_text: str, actual_text: str) -> bool:
    if _MULTI_BLANK_HINT_RE.search(expected_text) or _MULTI_BLANK_HINT_RE.search(
        actual_text
    ):
        return fill_blanks_equivalent(expected_text, actual_text)

    expected_membership, expected_body = _strip_membership_prefix(expected_text)
    actual_membership, actual_body = _strip_membership_prefix(actual_text)

    expected_set = _try_parse_set(expected_body)
    actual_set = _try_parse_set(actual_body)
    if expected_set is not None or actual_set is not None:
        if expected_set is None or actual_set is None:
            return False
        return _sets_equivalent(expected_set, actual_set)
    if _looks_like_set_notation(expected_body) or _looks_like_set_notation(
        actual_body
    ):
        return False

    expected_interval = _parse_interval(expected_body, membership=expected_membership)
    actual_interval = _parse_interval(actual_body, membership=actual_membership)
    if expected_interval is not None and actual_interval is not None:
        if not (expected_interval.ambiguous and actual_interval.ambiguous):
            return _intervals_equivalent(expected_interval, actual_interval)

    if expected_membership and _looks_like_interval_notation(expected_body):
        return False
    if actual_membership and _looks_like_interval_notation(actual_body):
        return False

    expected_value = _try_parse(expected_body)
    actual_value = _try_parse(actual_body)
    if expected_value is _UNPARSED or actual_value is _UNPARSED:
        return False
    return _parsed_equivalent(expected_value, actual_value)


def answers_equivalent(expected: object, actual: object) -> bool:
    try:
        expected_text = normalize_answer(expected)
        actual_text = normalize_answer(actual)
        if not expected_text or not actual_text:
            return False
        if expected_text == actual_text:
            return True
        return _answers_equivalent_text(expected_text, actual_text)
    except Exception:
        return False


def _option_set(value: object) -> frozenset[str] | None:
    if isinstance(value, (list, tuple, set, frozenset)):
        raw_items = list(value)
    else:
        try:
            text = unicodedata.normalize(
                "NFKC", str(value if value is not None else "")
            ).strip()
        except Exception:
            return None
        if not text:
            return None
        text = re.sub(r"[\s,，、;；/|]+", "", text)
        raw_items = list(text)
    options: list[str] = []
    for item in raw_items:
        try:
            token = unicodedata.normalize("NFKC", str(item or "")).strip()
        except Exception:
            return None
        if re.fullmatch(r"[A-Za-z]", token) is None:
            return None
        options.append(token.upper())
    return frozenset(options) if options else None


def multi_select_equivalent(expected: object, actual: object) -> bool:
    expected_options = _option_set(expected)
    actual_options = _option_set(actual)
    if expected_options is None or actual_options is None:
        return False
    return expected_options == actual_options


def _split_blanks(value: object) -> list[str] | None:
    try:
        text = unicodedata.normalize(
            "NFKC", str(value if value is not None else "")
        ).strip()
    except Exception:
        return None
    if not text:
        return None
    parts: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(text):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        elif depth == 0 and char in ";,|":
            parts.append(text[start:index])
            start = index + 1
    parts.append(text[start:])
    cleaned = [part.strip() for part in parts]
    if len(cleaned) < 2 or any(not part for part in cleaned):
        return None
    return cleaned


def fill_blanks_equivalent(expected: object, actual: object) -> bool:
    expected_parts = _split_blanks(expected)
    actual_parts = _split_blanks(actual)
    if expected_parts is None or actual_parts is None:
        return False
    if len(expected_parts) != len(actual_parts):
        return False
    return all(
        answers_equivalent(expected_part, actual_part)
        for expected_part, actual_part in zip(expected_parts, actual_parts, strict=True)
    )
