import re
from uuid import uuid4

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser
from app.models import AdminAuditLog

_SECRET_KEY = re.compile(r"cookie|token|password|passwd|apikey|authorization|privatekey|secret|redeemcode|codehash")
_SECRET_VALUE = re.compile(
    r"\bSTAIRS-[A-Z0-9]{8}-[A-Z0-9]{8}\b|\bBearer\s+\S+|"
    r"\bsk-[\w-]{8,}|\beyJ[\w-]+\.[\w-]+\.[\w-]+|"
    r"\b(?:set-cookie|cookie|password|passwd|api[_ -]?key|access[_ -]?token|refresh[_ -]?token)\s*[:=].*",
    re.IGNORECASE,
)


def _redact(value):
    if isinstance(value, dict):
        return {
            _SECRET_VALUE.sub("[redacted]", key): (
                "[redacted]" if _SECRET_KEY.search(re.sub(r"[^a-z0-9]", "", key.lower())) else _redact(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return _SECRET_VALUE.sub("[redacted]", value)
    return value


def record_audit(
    db: AsyncSession,
    request: Request,
    actor: CurrentUser,
    action: str,
    target_type: str,
    target_id: str | int,
    *,
    before: dict | None = None,
    after: dict | None = None,
) -> AdminAuditLog:
    request_id = getattr(request.state, "admin_audit_request_id", None)
    if request_id is None:
        request_id = request.state.admin_audit_request_id = uuid4().hex
    row = AdminAuditLog(
        actor_user_id=actor.id,
        actor_username=_redact(actor.username),
        actor_role=actor.role,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        before=_redact(before),
        after=_redact(after),
        request_id=request_id,
    )
    db.add(row)
    return row


def quota_audit(db: AsyncSession, request: Request, actor: CurrentUser, action: str, user_id: int):
    def capture(before: dict, after: dict) -> None:
        record_audit(db, request, actor, action, "user", user_id, before=before, after=after)

    return capture
