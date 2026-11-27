from __future__ import annotations

import copy
import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.core import storage_quota
from app.models import AdminAuditLog, ContentItem, LibraryResource, User
from app.schemas.math_bank import GaokaoQuestionRecord
from app.services.library import lock_library_write, lock_resource_write

DRAFT_KIND = "math_bank_draft"
CAPTURE_KIND = "web_capture"
SOURCE_MANUAL = "manual"
SOURCE_AI = "ai_candidate"
STATUS_DRAFT = "draft"
STATUS_VALIDATED = "validated"
STATUS_CONFLICT = "conflict"
STATUS_APPLIED = "applied"
MAX_RECORDS = 20
MAX_RECORDS_BYTES = 512 * 1024
MAX_CAPTURE_IDS = 20
MAX_PG_INT = 2_147_483_647
MAX_ISSUES = 50
MAX_TITLE = 255
MAX_NOTES = 20_000
REVISION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
ROW_FIELDS = (
    "subject",
    "kind",
    "source_type",
    "source_key",
    "stem",
    "answer",
    "explanation",
    "difficulty",
    "knowledge_point_ids",
    "verification_status",
    "created_by",
    "version",
)
_UNSET = object()


class MathIntakeError(Exception):
    def __init__(self, code: str, status_code: int = 422):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass
class _Report:
    report: dict
    fingerprint: str
    snapshots: list[dict]
    rows_by_key: dict[str, ContentItem]
    records_by_index: dict[int, GaokaoQuestionRecord]


class _Issues:
    def __init__(self) -> None:
        self.items: list[dict] = []
        self.dropped = 0

    def add(self, index: int, source_key: Any, loc: str, code: str, message: Any) -> None:
        if len(self.items) >= MAX_ISSUES:
            self.dropped += 1
            return
        self.items.append(
            {
                "index": index,
                "source_key": source_key if isinstance(source_key, str) else None,
                "loc": loc,
                "code": code,
                "message": _bounded(message),
            }
        )

    def finish(self) -> list[dict]:
        items = list(self.items)
        if self.dropped:
            items.append(
                {
                    "index": -1,
                    "source_key": None,
                    "loc": "issues",
                    "code": "issues_truncated",
                    "message": f"{self.dropped} more issues omitted",
                }
            )
        return items


def _bounded(value: Any, limit: int = 240) -> str:
    text = value if isinstance(value, str) else str(value)
    text = text.strip()
    return text if len(text) <= limit else text[:limit]


def _pydantic_code(detail: dict) -> str:
    code = str(detail.get("type") or "invalid")
    message = str(detail.get("msg") or "")
    prefix = "Value error, "
    if code == "value_error" and message.startswith(prefix):
        extracted = message[len(prefix):].strip().split()[0] if message[len(prefix):].strip() else ""
        if re.fullmatch(r"[a-z0-9_]+", extracted):
            return extracted
    return code


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    aware = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return aware.astimezone(timezone.utc).isoformat()


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _payload_bytes(payload: dict) -> bytes:
    return _canonical(payload).encode("utf-8")


def _normalize_origin(origin: str | None) -> str:
    if origin in (None, "manual"):
        return SOURCE_MANUAL
    if origin in ("ai", SOURCE_AI):
        return SOURCE_AI
    raise MathIntakeError("intake_origin_invalid")


def _normalize_title(value: Any) -> str:
    if not isinstance(value, str):
        raise MathIntakeError("intake_title_invalid")
    title = value.strip()
    if not title or len(title) > MAX_TITLE:
        raise MathIntakeError("intake_title_invalid")
    return title


def _normalize_revision(value: Any) -> str:
    if not isinstance(value, str):
        raise MathIntakeError("intake_revision_invalid")
    revision = value.strip()
    if not REVISION_RE.fullmatch(revision):
        raise MathIntakeError("intake_revision_invalid")
    return revision


def _normalize_notes(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise MathIntakeError("intake_notes_invalid")
    if len(value) > MAX_NOTES:
        raise MathIntakeError("intake_notes_invalid")
    return value


def _normalize_capture_ids(value: Any) -> list[int]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise MathIntakeError("intake_capture_ids_invalid")
    result: list[int] = []
    for item in value:
        if (
            isinstance(item, bool)
            or not isinstance(item, int)
            or item <= 0
            or item > MAX_PG_INT
        ):
            raise MathIntakeError("intake_capture_ids_invalid")
        if item not in result:
            result.append(item)
    if len(result) > MAX_CAPTURE_IDS:
        raise MathIntakeError("intake_too_many_captures")
    return result


def _check_records(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise MathIntakeError("intake_records_invalid")
    if len(value) > MAX_RECORDS:
        raise MathIntakeError("intake_too_many_records")
    try:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError):
        raise MathIntakeError("intake_records_invalid") from None
    if len(encoded) > MAX_RECORDS_BYTES:
        raise MathIntakeError("intake_records_too_large", 413)
    return value


async def _load_draft(db: AsyncSession, user: Any, draft_id: int) -> LibraryResource:
    row = await db.scalar(
        select(LibraryResource)
        .where(
            LibraryResource.id == draft_id,
            LibraryResource.user_id == user.id,
            LibraryResource.kind == DRAFT_KIND,
        )
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise MathIntakeError("intake_draft_not_found", 404)
    return row


def _payload_of(row: LibraryResource) -> dict:
    payload = row.payload if isinstance(row.payload, dict) else None
    if payload is None:
        raise MathIntakeError("intake_draft_corrupt", 409)
    return payload


def _version_of(payload: dict) -> int:
    value = payload.get("version")
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise MathIntakeError("intake_draft_corrupt", 409)
    return value


def _summary(row: LibraryResource, payload: dict) -> dict:
    records = payload.get("records")
    capture_ids = payload.get("capture_ids")
    return {
        "id": row.id,
        "title": row.title,
        "status": row.status,
        "version": _version_of(payload),
        "revision": payload.get("revision"),
        "record_count": len(records) if isinstance(records, list) else 0,
        "capture_ids": list(capture_ids) if isinstance(capture_ids, list) else [],
        "updated_at": _iso(row.updated_at),
        "submitted_at": payload.get("submitted_at"),
        "review_draft_id": payload.get("review_draft_id"),
    }


def _detail(row: LibraryResource, payload: dict) -> dict:
    records = payload.get("records")
    capture_ids = payload.get("capture_ids")
    return {
        "id": row.id,
        "title": row.title,
        "status": row.status,
        "version": _version_of(payload),
        "revision": payload.get("revision"),
        "records": records if isinstance(records, list) else [],
        "capture_ids": list(capture_ids) if isinstance(capture_ids, list) else [],
        "notes": payload.get("notes"),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        "preview": payload.get("preview"),
        "receipt": payload.get("receipt"),
        "submitted_at": payload.get("submitted_at"),
        "review_draft_id": payload.get("review_draft_id"),
    }


async def _check_quota(db: AsyncSession, user: Any, new_size: int, old_size: int) -> None:
    delta = new_size - old_size
    if delta <= 0:
        return
    usage = await storage_quota.storage_usage(db, user.id)
    used = storage_quota.total_bytes(usage)
    limit = storage_quota.storage_limit_bytes(user.plan)
    if used + delta > limit:
        raise MathIntakeError("intake_storage_quota_exceeded", 413)


def _new_payload(
    *,
    revision: str,
    records: list[Any],
    capture_ids: list[int],
    notes: str | None,
    origin: str,
) -> dict:
    return {
        "version": 1,
        "status": STATUS_DRAFT,
        "revision": revision,
        "records": records,
        "capture_ids": capture_ids,
        "notes": notes,
        "origin": origin,
        "preview": None,
        "preview_token": None,
        "preview_fingerprint": None,
        "preview_snapshots": None,
        "receipt": None,
        "submitted_at": None,
        "review_draft_id": None,
    }


async def create_draft(
    db: AsyncSession,
    user: Any,
    *,
    title: str,
    revision: str,
    records: list[dict],
    capture_ids: list[int],
    notes: str = "",
    origin: str = "manual",
) -> dict:
    await lock_resource_write(db, User, user.id)
    clean_title = _normalize_title(title)
    clean_revision = _normalize_revision(revision)
    clean_records = _check_records(records)
    clean_captures = _normalize_capture_ids(capture_ids)
    await _require_owned_captures(db, user, clean_captures)
    clean_notes = _normalize_notes(notes)
    clean_origin = _normalize_origin(origin)
    payload = _new_payload(
        revision=clean_revision,
        records=clean_records,
        capture_ids=clean_captures,
        notes=clean_notes,
        origin=clean_origin,
    )
    encoded = len(_payload_bytes(payload))
    await _check_quota(db, user, encoded, 0)
    row = LibraryResource(
        user_id=user.id,
        kind=DRAFT_KIND,
        title=clean_title,
        summary=None,
        status=STATUS_DRAFT,
        size_bytes=encoded,
        source_type=clean_origin,
        payload=payload,
        updated_at=_utcnow(),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _detail(row, _payload_of(row))


async def list_drafts(db: AsyncSession, user: Any) -> list[dict]:
    rows = (
        await db.execute(
            select(LibraryResource)
            .where(
                LibraryResource.user_id == user.id,
                LibraryResource.kind == DRAFT_KIND,
            )
            .order_by(LibraryResource.updated_at.desc(), LibraryResource.id.desc())
        )
    ).scalars().all()
    return [_summary(row, _payload_of(row)) for row in rows]


async def read_draft(db: AsyncSession, user: Any, draft_id: int) -> dict:
    row = await _load_draft(db, user, draft_id)
    return _detail(row, _payload_of(row))


async def submit_draft(
    db: AsyncSession, user: Any, draft_id: int, *, expected_version: int
) -> dict:
    await lock_resource_write(db, User, user.id)
    row = await _load_draft(db, user, draft_id)
    payload = _payload_of(row)
    if row.status == STATUS_APPLIED:
        raise MathIntakeError("intake_draft_applied", 409)
    if payload.get("submitted_at") is not None or payload.get("review_draft_id") is not None:
        raise MathIntakeError("intake_draft_submitted", 409)
    if isinstance(expected_version, bool) or not isinstance(expected_version, int):
        raise MathIntakeError("intake_version_conflict", 409)
    if expected_version != _version_of(payload):
        raise MathIntakeError("intake_version_conflict", 409)
    records = payload.get("records")
    if not isinstance(records, list) or not records:
        raise MathIntakeError("intake_submission_empty", 422)
    capture_ids = payload.get("capture_ids")
    if not isinstance(capture_ids, list):
        capture_ids = []
    await _require_owned_captures(db, user, capture_ids)
    next_payload = dict(payload)
    next_payload["submitted_at"] = _iso(_utcnow())
    next_payload["review_draft_id"] = None
    encoded = len(_payload_bytes(next_payload))
    await _check_quota(db, user, encoded, int(row.size_bytes or 0))
    row.payload = next_payload
    row.size_bytes = encoded
    row.updated_at = _utcnow()
    await db.commit()
    await db.refresh(row)
    return _detail(row, _payload_of(row))


async def withdraw_submission(
    db: AsyncSession, user: Any, draft_id: int, *, expected_version: int
) -> dict:
    await lock_resource_write(db, User, user.id)
    row = await _load_draft(db, user, draft_id)
    payload = _payload_of(row)
    if row.status == STATUS_APPLIED:
        raise MathIntakeError("intake_draft_applied", 409)
    if payload.get("review_draft_id") is not None:
        raise MathIntakeError("intake_draft_claimed", 409)
    if payload.get("submitted_at") is None:
        raise MathIntakeError("intake_draft_not_submitted", 409)
    if isinstance(expected_version, bool) or not isinstance(expected_version, int):
        raise MathIntakeError("intake_version_conflict", 409)
    if expected_version != _version_of(payload):
        raise MathIntakeError("intake_version_conflict", 409)
    next_payload = dict(payload)
    next_payload["submitted_at"] = None
    next_payload["review_draft_id"] = None
    encoded = len(_payload_bytes(next_payload))
    await _check_quota(db, user, encoded, int(row.size_bytes or 0))
    row.payload = next_payload
    row.size_bytes = encoded
    row.updated_at = _utcnow()
    await db.commit()
    await db.refresh(row)
    return _detail(row, _payload_of(row))


async def list_submissions(db: AsyncSession, user: Any) -> list[dict]:
    if getattr(user, "role", None) != "owner":
        raise MathIntakeError("owner_required", 403)
    rows = (
        await db.execute(
            select(LibraryResource)
            .where(LibraryResource.kind == DRAFT_KIND)
            .order_by(LibraryResource.updated_at.desc(), LibraryResource.id.desc())
        )
    ).scalars().all()
    items: list[dict] = []
    for row in rows:
        payload = _payload_of(row)
        submitted_at = payload.get("submitted_at")
        if not isinstance(submitted_at, str) or not submitted_at:
            continue
        records = payload.get("records")
        items.append(
            {
                "id": row.id,
                "title": row.title,
                "record_count": len(records) if isinstance(records, list) else 0,
                "revision": payload.get("revision"),
                "submitted_at": submitted_at,
                "review_draft_id": payload.get("review_draft_id"),
                "submitter_label": f"student-{row.user_id}",
            }
        )
    items.sort(key=lambda item: item["submitted_at"], reverse=True)
    return items


async def claim_submission(db: AsyncSession, user: Any, draft_id: int) -> dict:
    if getattr(user, "role", None) != "owner":
        raise MathIntakeError("owner_required", 403)
    source = await db.scalar(
        select(LibraryResource)
        .where(LibraryResource.id == draft_id, LibraryResource.kind == DRAFT_KIND)
        .execution_options(populate_existing=True)
    )
    if source is None:
        raise MathIntakeError("intake_submission_not_found", 404)
    source_payload = _payload_of(source)
    if not isinstance(source_payload.get("submitted_at"), str):
        raise MathIntakeError("intake_submission_not_found", 404)
    source_user_id = source.user_id
    for lock_id in sorted({source_user_id, user.id}):
        await lock_resource_write(db, User, lock_id)
    source = await db.scalar(
        select(LibraryResource)
        .where(LibraryResource.id == draft_id, LibraryResource.kind == DRAFT_KIND)
        .execution_options(populate_existing=True)
    )
    if source is None:
        raise MathIntakeError("intake_submission_not_found", 404)
    source_payload = _payload_of(source)
    if not isinstance(source_payload.get("submitted_at"), str):
        raise MathIntakeError("intake_submission_not_found", 404)
    review_id = source_payload.get("review_draft_id")
    claimed_by = source_payload.get("claimed_by")
    if review_id is not None:
        if claimed_by == user.id:
            try:
                return await read_draft(db, user, int(review_id))
            except MathIntakeError:
                raise MathIntakeError("intake_claim_missing", 409) from None
        raise MathIntakeError("intake_submission_claimed", 409)

    records = source_payload.get("records")
    if not isinstance(records, list) or not records:
        raise MathIntakeError("intake_submission_invalid", 409)
    raw_capture_ids = source_payload.get("capture_ids")
    if not isinstance(raw_capture_ids, list):
        raw_capture_ids = []
    capture_ids = _normalize_capture_ids(raw_capture_ids)
    source_user = await db.get(User, source_user_id)
    if source_user is None:
        raise MathIntakeError("intake_submission_invalid", 409)
    captures, missing = await _load_captures(db, source_user, capture_ids)
    if missing:
        raise MathIntakeError("intake_claim_capture_missing", 409)

    source_usage = await storage_quota.storage_usage(db, source_user_id)
    source_used = storage_quota.total_bytes(source_usage)
    source_limit = storage_quota.storage_limit_bytes(source_user.plan)
    owner_usage = await storage_quota.storage_usage(db, user.id)
    owner_used = storage_quota.total_bytes(owner_usage)
    owner_limit = storage_quota.storage_limit_bytes(user.plan)

    copies: list[LibraryResource] = []
    capture_sizes = 0
    for old_id in capture_ids:
        old = captures[old_id]
        copied_payload = copy.deepcopy(old.payload) if isinstance(old.payload, dict) else {}
        copied_size = len(_payload_bytes(copied_payload))
        copied = LibraryResource(
            user_id=user.id,
            kind=CAPTURE_KIND,
            title=old.title,
            summary=old.summary,
            status=old.status,
            size_bytes=copied_size,
            source_type=old.source_type,
            payload=copied_payload,
        )
        db.add(copied)
        copies.append(copied)
        capture_sizes += copied_size
    if copies:
        await db.flush()
    new_capture_ids = [copied.id for copied in copies]
    lineage_pairs = ", ".join(
        f"{old_id}->{new_id}" for old_id, new_id in zip(capture_ids, new_capture_ids)
    )
    lineage = (
        f"由学员草稿 #{source.id} 提交后复制；抓取快照 {lineage_pairs or '无'}。"
        "题目仍为待复核，未写入公共题库。"
    )
    source_notes = source_payload.get("notes")
    combined_notes = (
        f"{source_notes}\n\n{lineage}"
        if isinstance(source_notes, str) and source_notes.strip()
        else lineage
    )
    origin = source_payload.get("origin")
    if origin not in (SOURCE_MANUAL, SOURCE_AI):
        origin = SOURCE_MANUAL
    clone_payload = {
        "version": 1,
        "status": STATUS_DRAFT,
        "revision": source_payload.get("revision"),
        "records": copy.deepcopy(records),
        "capture_ids": new_capture_ids,
        "notes": combined_notes,
        "origin": origin,
        "preview": None,
        "preview_token": None,
        "preview_fingerprint": None,
        "preview_snapshots": None,
        "receipt": None,
        "submitted_at": None,
        "review_draft_id": None,
    }
    clone_size = len(_payload_bytes(clone_payload))
    clone = LibraryResource(
        user_id=user.id,
        kind=DRAFT_KIND,
        title=source.title,
        summary=None,
        status=STATUS_DRAFT,
        size_bytes=clone_size,
        source_type=origin,
        payload=clone_payload,
        updated_at=_utcnow(),
    )
    db.add(clone)
    await db.flush()

    claimed_at = _iso(_utcnow())
    source_next = dict(source_payload)
    source_next["review_draft_id"] = clone.id
    source_next["claimed_by"] = user.id
    source_next["claimed_at"] = claimed_at
    source_size = len(_payload_bytes(source_next))
    source_delta = source_size - int(source.size_bytes or 0)
    if (
        owner_used + capture_sizes + clone_size > owner_limit
        or source_used + max(0, source_delta) > source_limit
    ):
        await db.rollback()
        raise MathIntakeError("intake_storage_quota_exceeded", 413)

    source.payload = source_next
    source.size_bytes = source_size
    source.updated_at = _utcnow()
    try:
        await db.commit()
    except (IntegrityError, StaleDataError):
        await db.rollback()
        raise MathIntakeError("intake_claim_conflict", 409) from None
    await db.refresh(source)
    await db.refresh(clone)
    return _detail(clone, _payload_of(clone))


async def update_draft(
    db: AsyncSession,
    user: Any,
    draft_id: int,
    *,
    expected_version: int,
    title: Any = _UNSET,
    revision: Any = _UNSET,
    records: Any = _UNSET,
    capture_ids: Any = _UNSET,
    notes: Any = _UNSET,
) -> dict:
    await lock_resource_write(db, User, user.id)
    row = await _load_draft(db, user, draft_id)
    payload = _payload_of(row)
    if row.status == STATUS_APPLIED:
        raise MathIntakeError("intake_draft_applied", 409)
    if payload.get("submitted_at") is not None:
        raise MathIntakeError("intake_draft_submitted", 409)
    if isinstance(expected_version, bool) or not isinstance(expected_version, int):
        raise MathIntakeError("intake_version_conflict", 409)
    if expected_version != _version_of(payload):
        raise MathIntakeError("intake_version_conflict", 409)

    next_payload = dict(payload)
    next_title = row.title
    if title is not _UNSET:
        next_title = _normalize_title(title)
    if revision is not _UNSET:
        next_payload["revision"] = _normalize_revision(revision)
    if records is not _UNSET:
        next_payload["records"] = _check_records(records)
    if capture_ids is not _UNSET:
        clean_captures = _normalize_capture_ids(capture_ids)
        await _require_owned_captures(db, user, clean_captures)
        next_payload["capture_ids"] = clean_captures
    if notes is not _UNSET:
        next_payload["notes"] = _normalize_notes(notes)

    next_payload["version"] = expected_version + 1
    next_payload["status"] = STATUS_DRAFT
    next_payload["preview"] = None
    next_payload["preview_token"] = None
    next_payload["preview_fingerprint"] = None
    next_payload["preview_snapshots"] = None
    next_payload["receipt"] = None
    next_payload["submitted_at"] = None
    next_payload["review_draft_id"] = None

    encoded = len(_payload_bytes(next_payload))
    await _check_quota(db, user, encoded, int(row.size_bytes or 0))
    row.title = next_title
    row.status = STATUS_DRAFT
    row.payload = next_payload
    row.size_bytes = encoded
    row.updated_at = _utcnow()
    await db.commit()
    await db.refresh(row)
    return _detail(row, _payload_of(row))


def _desired(record: GaokaoQuestionRecord) -> dict[str, Any]:
    return {
        "source_key": record.source_key,
        "subject": record.subject,
        "kind": record.kind,
        "source_type": record.source_type,
        "stem": record.stem.model_dump(mode="json"),
        "answer": record.answer.model_dump(mode="json") if record.answer is not None else None,
        "explanation": (
            record.explanation.model_dump(mode="json") if record.explanation is not None else None
        ),
        "difficulty": record.difficulty if record.difficulty is not None else 1,
        "knowledge_point_ids": list(record.knowledge_point_ids),
        "verification_status": record.verification_status,
        "created_by": None,
    }


def _row_matches(row: ContentItem, desired: dict[str, Any]) -> bool:
    return all(_canonical(getattr(row, key)) == _canonical(value) for key, value in desired.items())


def _field_diff(row: ContentItem, desired: dict[str, Any]) -> list[dict]:
    diff: list[dict] = []
    for field, after in desired.items():
        before = getattr(row, field)
        if _canonical(before) != _canonical(after):
            diff.append({"field": field, "before": before, "after": after})
    return diff


def _stored_record(row: ContentItem) -> GaokaoQuestionRecord | None:
    stem = row.stem if isinstance(row.stem, dict) else {}
    difficulty = None if stem.get("difficulty_status") == "unmapped" else row.difficulty
    payload = {
        "source_key": row.source_key,
        "subject": row.subject,
        "kind": row.kind,
        "source_type": row.source_type,
        "created_by": row.created_by,
        "difficulty": difficulty,
        "verification_status": row.verification_status,
        "verification_approved": row.verification_status == "verified",
        "stem": row.stem,
        "answer": row.answer,
        "explanation": row.explanation,
        "knowledge_point_ids": row.knowledge_point_ids or [],
    }
    try:
        return GaokaoQuestionRecord.model_validate(payload)
    except ValidationError:
        return None


def _source_origin(source: Any) -> str:
    if source.repo_commit is not None:
        return "repo"
    return source.origin or "web"


def _figure_state(record: GaokaoQuestionRecord) -> list[tuple[str, str, str | None]]:
    return [(figure.path, figure.status, figure.sha256) for figure in _iter_figures(record)]


def _drift_reason(row: ContentItem, record: GaokaoQuestionRecord) -> str | None:
    if row.created_by is not None:
        return "target_is_private"
    if row.subject != "math" or row.kind != "exercise":
        return "target_identity_mismatch"
    if row.source_type != "bank":
        return "target_source_type_mismatch"
    stored = _stored_record(row)
    if stored is None:
        return "target_integrity_mismatch"
    existing = stored.stem.source
    incoming = record.stem.source
    if existing.revision == incoming.revision:
        for field in (
            "repo_commit",
            "file",
            "file_sha256",
            "url",
            "license",
            "permission_evidence",
        ):
            if getattr(existing, field) != getattr(incoming, field):
                return "target_drift"
        if _source_origin(existing) != _source_origin(incoming):
            return "target_drift"
        if existing.content_hash != incoming.content_hash:
            return "target_drift"
        if _figure_state(stored) != _figure_state(record):
            return "target_drift"
    elif existing.revision > incoming.revision:
        return "revision_regression"
    if row.verification_status == "verified" and record.verification_status != "verified":
        return "verified_downgrade"
    return None


def _iter_figures(record: GaokaoQuestionRecord):
    for figure in record.stem.figures:
        yield figure
    for option in record.stem.options:
        if option.figure is not None:
            yield option.figure
    if record.explanation is not None:
        for figure in record.explanation.figures:
            yield figure


def _ready_figures(record: GaokaoQuestionRecord | None) -> set[tuple[str, str | None]]:
    if record is None:
        return set()
    return {
        (figure.path, figure.sha256)
        for figure in _iter_figures(record)
        if figure.status == "ready"
    }


def _has_blocked_ready_figure(
    record: GaokaoQuestionRecord, existing_ready: set[tuple[str, str | None]]
) -> bool:
    return any(
        figure.status == "ready" and (figure.path, figure.sha256) not in existing_ready
        for figure in _iter_figures(record)
    )


def _answer_unknown(record: GaokaoQuestionRecord) -> bool:
    answer = record.answer
    if answer is None:
        return True
    kind = getattr(answer, "kind", None)
    if kind == "single":
        return getattr(answer, "value", None) is None
    if kind == "multiple":
        return getattr(answer, "values", None) is None
    if kind == "fill":
        return getattr(answer, "blanks", None) is None
    return False


def _pending_figure(record: GaokaoQuestionRecord) -> bool:
    return any(figure.status != "ready" for figure in _iter_figures(record))


def _row_signature(row: ContentItem) -> str:
    return _digest({field: getattr(row, field) for field in ROW_FIELDS})


def _draft_fingerprint(payload: dict) -> str:
    return _digest(
        {
            "revision": payload.get("revision"),
            "records": payload.get("records"),
            "capture_ids": payload.get("capture_ids"),
            "origin": payload.get("origin"),
        }
    )


def _url_key(value: str) -> tuple[str, str, str, str] | None:
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https"):
        return None
    host = (parts.hostname or "").lower()
    if not host:
        return None
    return (parts.scheme.lower(), host, parts.path.rstrip("/") or "/", parts.query)


def _file_key(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip().replace("\\", "/")
    return text.rsplit("/", 1)[-1].casefold()


def _upload_capture_matches(payload: dict, record: GaokaoQuestionRecord) -> bool:
    key = _file_key(record.stem.source.file)
    if not key:
        return False
    return any(
        isinstance(payload.get(field), str) and _file_key(payload.get(field)) == key
        for field in ("filename", "title")
    )


def _capture_matches(capture: LibraryResource, record: GaokaoQuestionRecord) -> bool:
    payload = capture.payload if isinstance(capture.payload, dict) else {}
    if payload.get("sha256") != record.stem.source.file_sha256:
        return False
    source_origin = record.stem.source.origin or "web"
    if source_origin == "upload":
        if capture.source_type != "upload" or payload.get("source_type") != "upload":
            return False
        return _upload_capture_matches(payload, record)
    if capture.source_type == "upload" or payload.get("source_type") == "upload":
        return False
    source_key = _url_key(record.stem.source.url or "")
    if source_key is None:
        return False
    for field in ("final_url", "requested_url", "url"):
        raw = payload.get(field)
        if isinstance(raw, str) and _url_key(raw) == source_key:
            return True
    return False


async def _require_owned_captures(
    db: AsyncSession, user: Any, capture_ids: list[int]
) -> None:
    if not capture_ids:
        return
    _, missing = await _load_captures(db, user, capture_ids)
    if missing:
        raise MathIntakeError("intake_capture_not_found", 404)


async def _load_captures(
    db: AsyncSession, user: Any, capture_ids: list[int]
) -> tuple[dict[int, LibraryResource], list[int]]:
    if not capture_ids:
        return {}, []
    rows = (
        await db.execute(
            select(LibraryResource)
            .where(
                LibraryResource.id.in_(capture_ids),
                LibraryResource.user_id == user.id,
                LibraryResource.kind == CAPTURE_KIND,
            )
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    found = {row.id: row for row in rows}
    missing = [capture_id for capture_id in capture_ids if capture_id not in found]
    return found, missing


async def _build_report(db: AsyncSession, user: Any, payload: dict) -> _Report:
    issues = _Issues()
    records = payload.get("records")
    if not isinstance(records, list):
        records = []
        issues.add(-1, None, "records", "records_invalid", "records must be a list")
    if not records:
        issues.add(-1, None, "records", "records_required", "draft has no records")
    revision = payload.get("revision")
    capture_ids = payload.get("capture_ids")
    if not isinstance(capture_ids, list):
        capture_ids = []
    origin = payload.get("origin")
    captures, missing_captures = await _load_captures(db, user, capture_ids)
    for capture_id in missing_captures:
        issues.add(
            -1,
            None,
            f"capture_ids[{capture_id}]",
            "capture_not_owned",
            "capture is missing or not owned by this user",
        )

    candidates: list[tuple[int, GaokaoQuestionRecord]] = []
    invalid: set[int] = set()
    seen_keys: dict[str, int] = {}

    for index, raw in enumerate(records):
        if not isinstance(raw, dict):
            issues.add(index, None, "record", "record_not_object", "record must be a JSON object")
            invalid.add(index)
            continue
        source_key = raw.get("source_key")
        source_key = source_key if isinstance(source_key, str) else None
        stem = raw.get("stem")
        source = stem.get("source") if isinstance(stem, dict) else None
        record_revision = source.get("revision") if isinstance(source, dict) else None
        if isinstance(record_revision, str) and record_revision != revision:
            issues.add(
                index,
                source_key,
                "stem.source.revision",
                "record_revision_mismatch",
                "record revision must equal draft revision",
            )
            invalid.add(index)
        if source_key is not None:
            if source_key in seen_keys:
                issues.add(
                    index,
                    source_key,
                    "source_key",
                    "duplicate_source_key",
                    f"source_key already used at index {seen_keys[source_key]}",
                )
                invalid.add(index)
                continue
            seen_keys[source_key] = index
        try:
            record = GaokaoQuestionRecord.model_validate(raw)
        except ValidationError as error:
            for detail in error.errors(include_url=False)[:MAX_ISSUES]:
                loc = ".".join(str(part) for part in detail.get("loc", ()))
                issues.add(
                    index,
                    source_key,
                    loc,
                    _pydantic_code(detail),
                    detail.get("msg"),
                )
            invalid.add(index)
            continue

        truth_ok = True
        if record.verification_status != "pending":
            issues.add(
                index,
                record.source_key,
                "verification_status",
                "verification_status_not_allowed",
                "intake records must stay pending",
            )
            truth_ok = False
        if record.verification_approved:
            issues.add(
                index,
                record.source_key,
                "verification_approved",
                "verification_approved_not_allowed",
                "intake records must not be approved",
            )
            truth_ok = False
        if not record.stem.needs_review:
            issues.add(
                index,
                record.source_key,
                "stem.needs_review",
                "needs_review_required",
                "intake records must need review",
            )
            truth_ok = False
        if _normalize_origin(origin) == SOURCE_AI and "ai_candidate_pending" not in record.stem.warnings:
            issues.add(
                index,
                record.source_key,
                "stem.warnings",
                "ai_candidate_pending_required",
                "AI records must carry the ai_candidate_pending warning",
            )
            truth_ok = False
        if not truth_ok:
            invalid.add(index)
            continue
        candidates.append((index, record))

    keys = [record.source_key for _, record in candidates]
    rows: list[ContentItem] = []
    if keys:
        rows = (
            await db.execute(
                select(ContentItem)
                .where(
                    ContentItem.subject == "math",
                    ContentItem.kind == "exercise",
                    ContentItem.source_key.in_(keys),
                )
                .execution_options(populate_existing=True)
            )
        ).scalars().all()
    rows_by_key: dict[str, ContentItem] = {}
    for row in rows:
        if row.source_key is not None and row.source_key not in rows_by_key:
            rows_by_key[row.source_key] = row

    plan: list[dict] = []
    records_by_index: dict[int, GaokaoQuestionRecord] = {}
    for index, record in candidates:
        if index in invalid:
            continue
        source_key = record.source_key
        row = rows_by_key.get(source_key)
        existing_ready = _ready_figures(
            _stored_record(row) if row is not None and row.created_by is None else None
        )
        if _has_blocked_ready_figure(record, existing_ready):
            issues.add(
                index,
                source_key,
                "stem.figures",
                "figure_ready_not_allowed",
                "new or changed ready figures must already exist in the public target",
            )
            invalid.add(index)
            continue
        if record.stem.source.repo_commit is None:
            if missing_captures:
                issues.add(
                    index,
                    source_key,
                    "capture_ids",
                    "capture_not_owned",
                    "web source capture is missing or not owned",
                )
                invalid.add(index)
                continue
            if not any(_capture_matches(capture, record) for capture in captures.values()):
                source_origin = record.stem.source.origin or "web"
                if source_origin == "upload":
                    issues.add(
                        index,
                        source_key,
                        "stem.source.file",
                        "upload_source_capture_mismatch",
                        "upload source file and sha256 must match an owned upload capture",
                    )
                else:
                    issues.add(
                        index,
                        source_key,
                        "stem.source.url",
                        "web_source_capture_mismatch",
                        "web source URL and sha256 must match an owned capture",
                    )
                invalid.add(index)
                continue

        if row is None:
            desired = _desired(record)
            plan.append(
                {
                    "index": index,
                    "source_key": source_key,
                    "action": "create",
                    "current_version": None,
                    "diff": [
                        {"field": field, "before": None, "after": value}
                        for field, value in desired.items()
                    ],
                }
            )
            records_by_index[index] = record
            continue
        reason = _drift_reason(row, record)
        if reason is not None:
            issues.add(index, source_key, "target", reason, f"target blocked: {reason}")
            plan.append(
                {
                    "index": index,
                    "source_key": source_key,
                    "action": "conflict",
                    "reason": reason,
                    "current_version": row.version,
                    "diff": [],
                }
            )
            continue
        desired = _desired(record)
        action = "skip" if _row_matches(row, desired) else "update"
        plan.append(
            {
                "index": index,
                "source_key": source_key,
                "action": action,
                "current_version": row.version,
                "diff": [] if action == "skip" else _field_diff(row, desired),
            }
        )
        records_by_index[index] = record

    counts = {"create": 0, "update": 0, "skip": 0, "conflict": 0}
    for entry in plan:
        counts[entry["action"]] += 1

    summary = {
        "total": len(records),
        "create": counts["create"],
        "update": counts["update"],
        "skip": counts["skip"],
        "conflict": counts["conflict"],
        "invalid": len(invalid),
        "needs_review": sum(1 for _, record in candidates if record.stem.needs_review),
        "unknown_answer": sum(1 for _, record in candidates if _answer_unknown(record)),
        "unknown_score": sum(
            1 for _, record in candidates if not record.stem.scoring.rule_known
        ),
        "estimated_difficulty": sum(
            1 for _, record in candidates if record.stem.difficulty_status == "estimated"
        ),
        "pending_figures": sum(1 for _, record in candidates if _pending_figure(record)),
    }
    valid = (
        bool(records)
        and not invalid
        and counts["conflict"] == 0
        and not missing_captures
    )
    token = secrets.token_urlsafe(32) if valid else None
    report = {
        "draft_id": None,
        "version": None,
        "revision": revision,
        "valid": valid,
        "dry_run": True,
        "preview_token": token,
        "summary": summary,
        "issues": issues.finish(),
        "plan": plan,
    }
    snapshots = [
        {
            "source_key": entry["source_key"],
            "id": rows_by_key[entry["source_key"]].id
            if entry["source_key"] in rows_by_key
            else None,
            "version": rows_by_key[entry["source_key"]].version
            if entry["source_key"] in rows_by_key
            else None,
            "signature": _row_signature(rows_by_key[entry["source_key"]])
            if entry["source_key"] in rows_by_key
            else None,
        }
        for entry in plan
    ]
    return _Report(
        report=report,
        fingerprint=_draft_fingerprint(payload),
        snapshots=snapshots,
        rows_by_key=rows_by_key,
        records_by_index=records_by_index,
    )


async def preview_draft(db: AsyncSession, user: Any, draft_id: int) -> dict:
    await lock_resource_write(db, User, user.id)
    row = await _load_draft(db, user, draft_id)
    payload = _payload_of(row)
    if row.status == STATUS_APPLIED:
        raise MathIntakeError("intake_draft_applied", 409)
    if _payload_of(row).get("submitted_at") is not None:
        raise MathIntakeError("intake_draft_submitted", 409)
    built = await _build_report(db, user, payload)
    report = built.report
    report["draft_id"] = row.id
    report["version"] = _version_of(payload)
    status = STATUS_DRAFT
    if report["valid"]:
        status = STATUS_VALIDATED
    elif report["summary"]["conflict"] > 0:
        status = STATUS_CONFLICT

    next_payload = dict(payload)
    next_payload["version"] = _version_of(payload)
    next_payload["status"] = status
    next_payload["preview"] = report
    next_payload["preview_token"] = report["preview_token"]
    next_payload["preview_fingerprint"] = built.fingerprint
    next_payload["preview_snapshots"] = built.snapshots
    next_payload["receipt"] = None

    encoded = len(_payload_bytes(next_payload))
    await _check_quota(db, user, encoded, int(row.size_bytes or 0))
    row.status = status
    row.payload = next_payload
    row.size_bytes = encoded
    row.updated_at = _utcnow()
    await db.commit()
    await db.refresh(row)
    return report


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _snapshot_key(snapshot: Any) -> str:
    return _canonical(snapshot)


async def apply_draft(
    db: AsyncSession,
    user: Any,
    draft_id: int,
    *,
    expected_version: int,
    preview_token: str,
    confirm_revision: str,
) -> dict:
    if getattr(user, "role", None) != "owner":
        raise MathIntakeError("owner_required", 403)
    if isinstance(expected_version, bool) or not isinstance(expected_version, int):
        raise MathIntakeError("intake_apply_conflict", 409)
    if not isinstance(preview_token, str) or not preview_token:
        raise MathIntakeError("intake_apply_conflict", 409)
    if not isinstance(confirm_revision, str) or not confirm_revision:
        raise MathIntakeError("intake_apply_conflict", 409)

    await lock_library_write(db)
    await lock_resource_write(db, User, user.id)
    row = await _load_draft(db, user, draft_id)
    payload = _payload_of(row)
    version = _version_of(payload)

    if row.status == STATUS_APPLIED:
        receipt = payload.get("receipt")
        if (
            isinstance(receipt, dict)
            and expected_version == version
            and confirm_revision == receipt.get("revision")
            and payload.get("applied_token_digest") == _token_digest(preview_token)
        ):
            return receipt
        raise MathIntakeError("intake_apply_conflict", 409)
    if payload.get("submitted_at") is not None:
        raise MathIntakeError("intake_draft_submitted", 409)
    if expected_version != version:
        raise MathIntakeError("intake_apply_conflict", 409)
    if confirm_revision != payload.get("revision"):
        raise MathIntakeError("intake_confirm_revision_mismatch", 409)
    stored_token = payload.get("preview_token")
    if not isinstance(stored_token, str) or not stored_token:
        raise MathIntakeError("intake_preview_required", 409)
    if not secrets.compare_digest(stored_token, preview_token):
        raise MathIntakeError("intake_preview_token_invalid", 409)
    if _draft_fingerprint(payload) != payload.get("preview_fingerprint"):
        raise MathIntakeError("intake_preview_stale", 409)

    built = await _build_report(db, user, payload)
    if not built.report["valid"]:
        raise MathIntakeError("intake_preview_stale", 409)
    stored_snapshots = payload.get("preview_snapshots")
    if not isinstance(stored_snapshots, list):
        raise MathIntakeError("intake_preview_stale", 409)
    if [_snapshot_key(item) for item in built.snapshots] != [
        _snapshot_key(item) for item in stored_snapshots
    ]:
        raise MathIntakeError("intake_preview_stale", 409)

    plan = built.report["plan"]
    for entry in plan:
        if entry["action"] in ("create", "update") and entry["index"] not in built.records_by_index:
            raise MathIntakeError("intake_preview_stale", 409)
        if entry["action"] != "update":
            continue
        target = built.rows_by_key.get(entry["source_key"])
        if target is None or target.version != entry.get("current_version"):
            raise MathIntakeError("intake_preview_stale", 409)

    counts = {"create": 0, "update": 0, "skip": 0}
    for entry in plan:
        if entry["action"] in counts:
            counts[entry["action"]] += 1
    applied_at = _iso(_utcnow())
    receipt = {
        "draft_id": row.id,
        "revision": payload.get("revision"),
        "created": counts["create"],
        "updated": counts["update"],
        "skipped": counts["skip"],
        "applied_at": applied_at,
        "source_keys": [
            entry["source_key"] for entry in plan if entry.get("source_key") is not None
        ],
    }
    next_payload = dict(payload)
    next_payload["status"] = STATUS_APPLIED
    next_payload["receipt"] = receipt
    next_payload["preview"] = None
    next_payload["preview_token"] = None
    next_payload["preview_fingerprint"] = None
    next_payload["preview_snapshots"] = None
    next_payload["applied_token_digest"] = _token_digest(preview_token)
    next_payload["applied_at"] = applied_at
    next_size = len(_payload_bytes(next_payload))
    await _check_quota(db, user, next_size, int(row.size_bytes or 0))

    for entry in plan:
        action = entry["action"]
        if action == "skip":
            continue
        record = built.records_by_index.get(entry["index"])
        if record is None:
            raise MathIntakeError("intake_preview_stale", 409)
        desired = _desired(record)
        if action == "create":
            db.add(ContentItem(**desired))
        elif action == "update":
            target = built.rows_by_key.get(entry["source_key"])
            if target is None:
                raise MathIntakeError("intake_preview_stale", 409)
            for field, value in desired.items():
                setattr(target, field, value)
        else:
            raise MathIntakeError("intake_preview_stale", 409)

    audit = AdminAuditLog(
        actor_user_id=user.id,
        actor_username=getattr(user, "username", None),
        actor_role=getattr(user, "role", "owner"),
        action="math_bank_intake_apply",
        target_type=DRAFT_KIND,
        target_id=str(row.id),
        before={
            "status": row.status,
            "version": version,
            "revision": payload.get("revision"),
        },
        after={"receipt": receipt},
        request_id=secrets.token_hex(16),
    )
    db.add(audit)

    row.status = STATUS_APPLIED
    row.payload = next_payload
    row.size_bytes = next_size
    row.updated_at = _utcnow()

    try:
        await db.commit()
    except (IntegrityError, StaleDataError):
        await db.rollback()
        raise MathIntakeError("intake_commit_conflict", 409) from None
    await db.refresh(row)
    return receipt


def contract_rules() -> list[str]:
    return [
        "Drafts are private to their owner; every read, update and preview is scoped by user id.",
        "Draft status is one of draft, validated, conflict or applied; applied drafts cannot be edited.",
        "A draft holds at most 20 records and at most 512 KiB of raw record JSON.",
        "A draft references at most 20 captures, and create or update rejects captures that are missing or not owned.",
        "Every intake record stays pending, unapproved and needs_review=true; AI drafts must carry the ai_candidate_pending warning.",
        "Unknown answers, scores and difficulty stay unknown; estimated difficulty requires a source.",
        "Ready figures are only allowed when an identical ready figure already exists on the public target; otherwise use pending or missing.",
        "Repo-origin sources keep their commit and omit the web/upload discriminator; web-origin sources require a public http(s) URL, the capture file sha256 and non-empty permission evidence.",
        "Upload-origin sources require a file name, file sha256 and non-empty permission evidence; a URL is optional but must be public.",
        "Every web-origin record must match one owned web capture by URL and sha256; upload-origin records must match one owned upload capture by file name and sha256.",
        "Submit shares only a safe metadata summary with the owner queue; submission freezes the draft until withdrawn or claimed.",
        "Claim copies the submitted draft and its private captures to the owner as a normal review draft; the original stays private and nothing is published.",
        "Preview is a dry run; it reports invalid records, conflicts, per-record diffs and target versions without writing public content.",
        "Only the owner role may apply; apply revalidates under a lock and rolls back the whole batch on any conflict.",
        "Apply requires the preview token bound to the current draft content and target snapshots, plus the exact revision as confirmation.",
        "Repeated apply with the same body returns the original receipt; a stale version, token or target returns 409.",
    ]
