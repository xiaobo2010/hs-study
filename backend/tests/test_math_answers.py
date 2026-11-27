import pytest

from app.services.math_answers import (
    answers_equivalent,
    fill_blanks_equivalent,
    multi_select_equivalent,
    normalize_answer,
)


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        (" (2, -3) ", "(2,-3)"),
        ("1/2", "0.5"),
        ("x+1", "1+x"),
        ("x^2+2x+1", "(x+1)^2"),
        ("a ≥ 1", "1 <= a"),
        ("x > 1", "1 < x"),
        ("2*x >= 2", "x>=1"),
        ("A", "a"),
        (r"\frac{1}{2}", "0.5"),
        ("50%", "0.5"),
        ("50 %", "0.5"),
        (r"50 \%", "0.5"),
        (r"\frac{\sqrt{2}}{2}", "√2/2"),
        (r"\sqrt{2}", "√2"),
        (r"\frac{1}{\sqrt{2}}", "1/√2"),
        (r"\sqrt[3]{8}", "2"),
        ("2√3", "2sqrt(3)"),
        ("2*sqrt(3)", "2√3"),
        (r"\frac12", "0.5"),
        (r"\dfrac{1}{2}", "0.5"),
        ("{1,2}", "{2,1}"),
        ("{1,2}", "{1,2,2}"),
        ("{1,2,}", "{2,1}"),
        ("{1,2}∪{3}", "{3,1,2}"),
        ("{1,2}∩{2,3}", "{2}"),
        ("{1,2}∩{3}", "∅"),
        ("{1,2}∪{2,3}∩{3}", "{1,2,3}"),
        ("∅", "{}"),
        ("x∈{1,2}", "{2,1}"),
        ("[1,+∞)", "x>=1"),
        (r"[1,+\infty)", "x>=1"),
        (r"x \geqslant 1", "x>=1"),
        (r"x \leqslant 1", "x<=1"),
        ("(-∞,2]", "x<=2"),
        ("[-∞,2]", "x<=2"),
        ("[1,2)", "1<=x<2"),
        ("(1,2]", "1<x<=2"),
        ("(1,2)", "1<x<2"),
        ("(2,3)", "3>x>2"),
        ("x∈[1,2]", "[1,2]"),
        ("x=1", "1"),
        ("a_n=2n", "2n"),
        ("a_{n}", "a_n"),
        ("1；15", "1,15"),
        ("1;15", "1；15"),
        (0, "0"),
    ],
)
def test_equivalent_answers(expected, actual):
    assert answers_equivalent(expected, actual) is True


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ("x > 1", "x >= 1"),
        ("(2, -3)", "(-3, 2)"),
        ("(2,3)", "(3,2)"),
        ("x+1", "x+2"),
        ("a >= 1", "a <= 1"),
        ("", ""),
        ("1", "__import__('os').system('true')"),
        ("1", "constructor"),
        ("1", "eval('1')"),
        ("1", "x" * 201),
        ("[", "1"),
        ("(1,2", "1<x<2"),
        ("{1,2", "{2,1}"),
        ("[1,2]", "(1,2)"),
        ("(1,2)", "[1,2]"),
        ("[1,2]", "1<x<2"),
        ("[1,+∞)", "x>1"),
        ("{1,2}", "{2,3}"),
        ("{x=1}", "{1}"),
        ("{x=1}", "{1=x}"),
        ("{x|x>1}", "{x|x>2}"),
        ("{1,2}∩{2}", "{1,2}"),
        ("{1,2}∩{2,3}", "{3}"),
        ("{1,2}", "(1,2)"),
        ("x=1", "2"),
        ("x=2x", "2x"),
        ("x=y", "y"),
        ("BC", "CB"),
        ("AB", "BA"),
        ("1；15", "15；1"),
        ("1；15", "1"),
        ("1,15", "15,1"),
    ],
)
def test_non_equivalent_answers(expected, actual):
    assert answers_equivalent(expected, actual) is False


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ("BC", "CB"),
        ("B,C", "BC"),
        (" B C ", "cb"),
        (["B", "C"], "cb"),
        (("C", "B"), "B、C"),
        ("A", "a"),
    ],
)
def test_multi_select_equivalent_ignores_order_and_separators(expected, actual):
    assert multi_select_equivalent(expected, actual) is True


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ("BC", "B"),
        ("BC", "BD"),
        ("A", "AB"),
        ("", "A"),
        (None, "A"),
        ("答案：B", "B"),
    ],
)
def test_multi_select_equivalent_rejects_invalid_or_partial_answers(expected, actual):
    assert multi_select_equivalent(expected, actual) is False


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ("1；15", "1,15"),
        ("1;15", "1；15"),
        ("(1,2)；3", "(1,2),3"),
    ],
)
def test_fill_blanks_equivalent_compares_separate_blanks(expected, actual):
    assert fill_blanks_equivalent(expected, actual) is True


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ("1；15", "15；1"),
        ("1；15", "1"),
        ("1；15", "1；"),
    ],
)
def test_fill_blanks_equivalent_requires_same_blank_count_and_order(expected, actual):
    assert fill_blanks_equivalent(expected, actual) is False


def test_normalization_handles_full_width_text():
    assert normalize_answer("ｘ ≥ １") == "x>=1"
    assert normalize_answer(0) == "0"


def test_normalization_handles_latex_roots_and_fractions():
    assert normalize_answer(r"\sqrt{2}") == "sqrt(2)"
    assert normalize_answer(r"\frac{\sqrt{2}}{2}") == "((sqrt(2))/(2))"
