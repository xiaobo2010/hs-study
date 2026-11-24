from __future__ import annotations

import base64
import binascii
import hashlib
import json
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage_quota
from app.models import ContentItem
from app.models.wenshu import WenshuProfile

SUBJECT = "chinese"
SOURCE_PREFIX = "wenshu:"
MAX_ME_BYTES = 2 * 1024 * 1024

OBJECT_COLLECTIONS = (
    "materials",
    "passages",
    "questions",
    "frames",
    "mothers",
    "lexicon",
    "langup",
    "daily",
    "essays",
)
STRING_COLLECTIONS = ("units", "lexcats")
SINGLE_COLLECTIONS = ("cognition", "material")
COLLECTIONS = frozenset((*OBJECT_COLLECTIONS, *STRING_COLLECTIONS, *SINGLE_COLLECTIONS))


class WenshuError(Exception):
    pass


class WenshuVersionConflict(WenshuError):
    def __init__(self, current: int):
        self.current = current
        super().__init__("wenshu_version_conflict")


class WenshuVersionRequired(WenshuError):
    pass


class WenshuVersionMismatch(WenshuError):
    pass


class WenshuPayloadTooLarge(WenshuError):
    pass


class WenshuPayloadInvalid(WenshuError):
    pass


class WenshuInvalidCursor(WenshuError):
    pass


class WenshuQuotaExceeded(WenshuError):
    def __init__(self, used: int, limit: int):
        self.used = used
        self.limit = limit
        super().__init__("storage_quota_exceeded")


def _collection(row: ContentItem) -> str | None:
    stem = row.stem if isinstance(row.stem, dict) else {}
    value = stem.get("collection")
    if isinstance(value, str) and value in COLLECTIONS:
        return value
    key = row.source_key or ""
    if key.startswith(SOURCE_PREFIX):
        name = key.split(":", 2)[1]
        if name in COLLECTIONS:
            return name
    return None


def _payload(row: ContentItem) -> Any:
    stem = row.stem if isinstance(row.stem, dict) else {}
    if "payload" in stem:
        return stem["payload"]
    return {key: value for key, value in stem.items() if key != "collection"}


def _wenshu_filter() -> tuple:
    return (
        ContentItem.subject == SUBJECT,
        or_(
            ContentItem.source_key.startswith(SOURCE_PREFIX),
            ContentItem.stem["collection"].as_string().in_(tuple(COLLECTIONS)),
        ),
    )


def _revision(library: dict[str, Any]) -> str:
    body = {key: value for key, value in library.items() if key != "revision"}
    encoded = json.dumps(
        body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


async def load_library(db: AsyncSession) -> dict[str, Any]:
    rows = (
        await db.scalars(
            select(ContentItem).where(*_wenshu_filter()).order_by(ContentItem.id)
        )
    ).all()
    groups: dict[str, list[Any]] = {
        name: [] for name in (*OBJECT_COLLECTIONS, *STRING_COLLECTIONS)
    }
    cognition: dict[str, Any] = {}
    material = ""
    for row in rows:
        name = _collection(row)
        if name is None:
            continue
        value = _payload(row)
        if name == "cognition":
            if isinstance(value, dict):
                cognition = value
            continue
        if name == "material":
            if isinstance(value, str):
                material = value
            continue
        if name in STRING_COLLECTIONS:
            if isinstance(value, str):
                groups[name].append(value)
            elif isinstance(value, list):
                groups[name].extend(item for item in value if isinstance(item, str))
            continue
        if isinstance(value, dict):
            groups[name].append(value)
    library: dict[str, Any] = {
        "revision": "",
        "essays": groups["essays"],
        "passages": groups["passages"],
        "cards": groups["materials"],
        "questions": groups["questions"],
        "frames": groups["frames"],
        "mothers": groups["mothers"],
        "lexicon": groups["lexicon"],
        "lexcats": groups["lexcats"],
        "drills": groups["langup"],
        "quotes": groups["daily"],
        "cognition": cognition,
        "units": groups["units"],
        "material": material,
    }
    library["revision"] = _revision(library)
    return library


async def _materials(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await db.scalars(
            select(ContentItem).where(*_wenshu_filter()).order_by(ContentItem.id)
        )
    ).all()
    cards: list[dict[str, Any]] = []
    for row in rows:
        if _collection(row) != "materials":
            continue
        value = _payload(row)
        if isinstance(value, dict):
            cards.append(value)
    return cards


def _search_text(value: Any) -> str:
    parts: list[str] = []
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, str):
            parts.append(current)
        elif isinstance(current, (int, float)) and not isinstance(current, bool):
            parts.append(str(current))
        elif isinstance(current, dict):
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
    return " ".join(parts).casefold()


def _encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(
        json.dumps({"o": offset}, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")


def _decode_cursor(cursor: str) -> int:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii"))
        value = json.loads(raw)
        offset = value["o"]
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise ValueError
        return offset
    except (
        ValueError,
        KeyError,
        TypeError,
        json.JSONDecodeError,
        UnicodeEncodeError,
        binascii.Error,
    ) as exc:
        raise WenshuInvalidCursor from exc


async def search_cards(
    db: AsyncSession,
    *,
    q: str | None = None,
    card_type: str | None = None,
    theme: str | None = None,
    cursor: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    cards = await _materials(db)
    needle = q.strip().casefold() if q and q.strip() else ""
    if card_type and card_type.strip():
        wanted = card_type.strip().casefold()
        cards = [
            card
            for card in cards
            if isinstance(card.get("type"), str) and card["type"].casefold() == wanted
        ]
    if theme and theme.strip():
        wanted = theme.strip()
        cards = [
            card
            for card in cards
            if isinstance(card.get("themes"), list) and wanted in card["themes"]
        ]
    if needle:
        cards = [card for card in cards if needle in _search_text(card)]
    offset = _decode_cursor(cursor) if cursor else 0
    page = cards[offset : offset + limit]
    next_offset = offset + len(page)
    return {
        "items": page,
        "nextCursor": _encode_cursor(next_offset) if next_offset < len(cards) else None,
    }


def _empty_me() -> dict[str, Any]:
    return {
        "fav": [],
        "myCards": [],
        "myEssays": [],
        "myPassages": [],
        "notes": {},
        "drafts": {},
        "practice": {},
        "questionDrafts": {},
        "langup": {},
        "read": [],
        "version": 0,
    }


def _me_view(data: Any, version: int) -> dict[str, Any]:
    view = _empty_me()
    if isinstance(data, dict):
        view.update(data)
    view["version"] = int(version)
    return view


async def get_me(db: AsyncSession, user_id: int) -> dict[str, Any]:
    row = await db.scalar(
        select(WenshuProfile).where(WenshuProfile.user_id == user_id)
    )
    return _me_view(row.data, row.version) if row else _empty_me()


def _payload_size(value: Any) -> int:
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise WenshuPayloadInvalid from exc
    return len(encoded.encode("utf-8"))


def _if_match_version(value: str | None) -> int | str | None:
    if value is None:
        return None
    text = value.strip()
    if text == "*":
        return "*"
    if text.startswith("W/"):
        text = text[2:].strip()
    if len(text) >= 2 and text.startswith('"') and text.endswith('"'):
        text = text[1:-1]
    if not text.isdigit() or len(text) > 18:
        raise WenshuPayloadInvalid
    return int(text)


async def _expected_version(
    db: AsyncSession,
    user_id: int,
    body_version: int | None,
    if_match: str | None,
) -> int:
    header = _if_match_version(if_match)
    if header == "*":
        current = await db.scalar(
            select(WenshuProfile.version).where(WenshuProfile.user_id == user_id)
        )
        if current is None:
            raise WenshuVersionConflict(0)
        header = int(current)
    if body_version is not None and header is not None and body_version != header:
        raise WenshuVersionMismatch
    expected = body_version if body_version is not None else header
    if expected is None:
        raise WenshuVersionRequired
    return expected


async def put_me(
    db: AsyncSession,
    user,
    data: dict[str, Any],
    body_version: int | None,
    if_match: str | None,
) -> dict[str, Any]:
    expected = await _expected_version(db, user.id, body_version, if_match)
    row = await db.scalar(
        select(WenshuProfile).where(WenshuProfile.user_id == user.id)
    )
    current = int(row.version) if row else 0
    if expected != current:
        raise WenshuVersionConflict(current)

    size = _payload_size(data)
    if size > MAX_ME_BYTES:
        raise WenshuPayloadTooLarge

    usage = await storage_quota.storage_usage(db, user.id)
    used = storage_quota.total_bytes(usage)
    if row is not None:
        used -= int(row.size_bytes or 0)
    limit = storage_quota.storage_limit_bytes(user.plan)
    if used + size > limit:
        raise WenshuQuotaExceeded(used + size, limit)

    if row is None:
        db.add(
            WenshuProfile(user_id=user.id, version=1, size_bytes=size, data=data)
        )
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise WenshuVersionConflict(1) from exc
        return _me_view(data, 1)

    result = await db.execute(
        update(WenshuProfile)
        .where(WenshuProfile.user_id == user.id, WenshuProfile.version == expected)
        .values(data=data, size_bytes=size, version=WenshuProfile.version + 1)
    )
    await db.commit()
    if result.rowcount != 1:
        latest = await db.scalar(
            select(WenshuProfile.version).where(WenshuProfile.user_id == user.id)
        )
        raise WenshuVersionConflict(int(latest or 0))
    return _me_view(data, expected + 1)
