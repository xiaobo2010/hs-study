import math
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.schemas.common import APIModel
from app.schemas.library import InkDocumentIn

MAX_PLOT_FUNCTIONS = 8
MAX_PLOT_RANGE = 1_000_000.0
MAX_EXPRESSION_LENGTH = 160

HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]


def validate_plot_range(value: object) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("plot range must contain exactly two values")
    numbers: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError("plot range values must be numbers")
        if not math.isfinite(item) or abs(item) > MAX_PLOT_RANGE:
            raise ValueError("plot range value out of bounds")
        numbers.append(float(item))
    if numbers[0] >= numbers[1]:
        raise ValueError("plot range minimum must be less than maximum")
    return numbers


class PlotFunctionIn(APIModel):
    model_config = ConfigDict(extra="forbid")

    expression: str = Field(min_length=1, max_length=MAX_EXPRESSION_LENGTH)
    color: HexColor | None = None
    visible: bool = True


class PlotStateIn(APIModel):
    model_config = ConfigDict(extra="forbid")

    functions: list[PlotFunctionIn] = Field(
        default_factory=list, max_length=MAX_PLOT_FUNCTIONS
    )
    x_range: list[float] = Field(default_factory=lambda: [-10.0, 10.0], min_length=2, max_length=2)
    y_range: list[float] = Field(default_factory=lambda: [-10.0, 10.0], min_length=2, max_length=2)
    annotation: InkDocumentIn | None = None

    @field_validator("x_range", "y_range", mode="before")
    @classmethod
    def _check_range(cls, value: object) -> list[float]:
        return validate_plot_range(value)


class CalculatorStateIn(APIModel):
    model_config = ConfigDict(extra="forbid")

    expression: str = Field(default="", max_length=MAX_EXPRESSION_LENGTH)
    angle_mode: Literal["deg", "rad"] = "rad"


class MathLabAskIn(APIModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["plot", "calculator"]
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    state: PlotStateIn | CalculatorStateIn

    @model_validator(mode="after")
    def _state_matches_mode(self) -> "MathLabAskIn":
        expected = PlotStateIn if self.mode == "plot" else CalculatorStateIn
        if not isinstance(self.state, expected):
            raise ValueError("math_lab_state_mismatch")
        return self


class PlotFunctionOut(APIModel):
    model_config = ConfigDict(extra="forbid")

    expression: str = Field(min_length=1, max_length=MAX_EXPRESSION_LENGTH)
    color: HexColor | None = None
    visible: bool = True


class PlotProposalOut(APIModel):
    model_config = ConfigDict(extra="forbid")

    functions: list[PlotFunctionOut] = Field(max_length=MAX_PLOT_FUNCTIONS)
    x_range: list[float] = Field(min_length=2, max_length=2)
    y_range: list[float] = Field(min_length=2, max_length=2)

    @field_validator("x_range", "y_range", mode="before")
    @classmethod
    def _check_range(cls, value: object) -> list[float]:
        return validate_plot_range(value)


class CalculatorProposalOut(APIModel):
    model_config = ConfigDict(extra="forbid")

    expression: str = Field(max_length=MAX_EXPRESSION_LENGTH)
    angle_mode: Literal["deg", "rad"]


class MathLabAnswerOut(APIModel):
    answer: str = Field(min_length=1, max_length=4000)
    proposal: PlotProposalOut | CalculatorProposalOut | None = None
