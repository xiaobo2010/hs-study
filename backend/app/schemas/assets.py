from datetime import datetime

from app.schemas.common import APIModel


class AssetOut(APIModel):
    id: int
    mime: str
    size_bytes: int
    sha256: str
    original_name: str | None
    ocr_status: str
    ocr_engine: str | None
    created_at: datetime


class OcrResultOut(APIModel):
    status: str
    text: str
    engine: str
    units: int
    request_id: str


class OcrStoredOut(APIModel):
    status: str
    text: str | None
    engine: str | None
    ocr_at: datetime | None
