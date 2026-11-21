from datetime import datetime

from app.schemas.common import APIModel


class DiagnoseIn(APIModel):
    text: str | None = None
    image_asset_id: int | None = None


class VariantGenerateIn(APIModel):
    source_item_id: int


class VariantOut(APIModel):
    id: str
    label: str
    stem: str
    hint: str
    kind: str = "variant_isomorphic"
    verification_status: str = "pending"
    source_item_id: int | None = None


class MistakeOut(APIModel):
    id: str
    stem: str
    knowledge: str
    error_type: str
    status: str
    date: str
    analysis: str


class MistakeAttemptIn(APIModel):
    answer: str
    hint_used: bool = False
    duration_s: int | None = None


class MistakeAttemptOut(APIModel):
    attempt_id: int
    correct: bool
    mastery: int | None = None
    next_review_at: datetime | None = None
    analysis: str = ""


class VariantAttemptOut(APIModel):
    attempt_id: int
    correct: bool
    mastery: int | None = None
    next_review_at: datetime | None = None
    analysis: str = ""


class MasteredOut(APIModel):
    acknowledged: bool
    note: str
