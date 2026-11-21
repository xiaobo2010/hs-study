import pytest

from app.services.math_answers import answers_equivalent, normalize_answer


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
    ],
)
def test_equivalent_answers(expected, actual):
    assert answers_equivalent(expected, actual) is True


@pytest.mark.parametrize(
    ("expected", "actual"),
    [
        ("x > 1", "x >= 1"),
        ("(2, -3)", "(-3, 2)"),
        ("x+1", "x+2"),
        ("a >= 1", "a <= 1"),
        ("", ""),
        ("1", "__import__('os').system('true')"),
    ],
)
def test_non_equivalent_answers(expected, actual):
    assert answers_equivalent(expected, actual) is False


def test_normalization_handles_full_width_text():
    assert normalize_answer("ｘ ≥ １") == "x>=1"
