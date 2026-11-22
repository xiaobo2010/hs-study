from typing import Literal

from pydantic import Field

from app.schemas.common import APIModel


class TtsRequest(APIModel):
    text: str = Field(min_length=1, max_length=1000)
    voice: Literal[
        "zh-CN-XiaoxiaoNeural", "zh-CN-YunxiNeural", "en-US-AriaNeural", "en-US-GuyNeural"
    ] | None = None
    rate: Literal["-20%", "+0%", "+20%"] | None = None


class SttResultOut(APIModel):
    text: str
    model: str
    request_id: str
