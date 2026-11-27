from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StringConstraints

from app.schemas.common import APIModel

WebSearchQuery = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]
WebSearchTimeRange = Literal["day", "week", "month", "year"]


class WebSearchStatusOut(APIModel):
    available: bool
    provider: Literal["tavily"] = "tavily"


class WebSearchRequest(APIModel):
    model_config = ConfigDict(extra="forbid")

    query: WebSearchQuery
    max_results: int = Field(default=5, ge=1, le=5)
    time_range: WebSearchTimeRange | None = None


class WebSearchResultOut(APIModel):
    title: str
    url: str
    content: str
    published_date: str | None = None
    score: float | None = None
    truncated: bool = False


class WebSearchResponse(APIModel):
    provider: Literal["tavily"] = "tavily"
    query: str
    searched_at: datetime
    time_range: WebSearchTimeRange | None = None
    truncated: bool = False
    request_id: str | None = None
    results: list[WebSearchResultOut]


class WebSearchExtractRequest(APIModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2048)


class WebSearchExtractResponse(APIModel):
    provider: Literal["tavily"] = "tavily"
    title: str
    url: str
    content: str
    fetched_at: datetime
    truncated: bool = False
    request_id: str | None = None
