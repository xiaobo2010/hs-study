from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.config import ai_settings
from app.ai.quota import PLAN_RANK, sync_plan_budget
from app.core.config import settings
from app.core.grants import effective_plan
from app.core.session import get_session_store, session_ttl
from app.db.engine import get_db
from app.models import User


@dataclass
class CurrentUser:
    id: int
    authentik_uid: str
    username: str | None
    email: str | None
    name: str | None
    role: str
    groups: list[str] = field(default_factory=list)
    plan: str = "free"

    @property
    def is_owner(self) -> bool:
        return self.role == "owner"


def parse_groups(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [item.strip() for item in re.split(r"[|,]", raw) if item.strip()]


def role_from_groups(groups: list[str]) -> str:
    return "owner" if "admins" in groups else "student"


def plan_from_groups(groups: list[str], role: str) -> str:
    if role == "owner":
        return "owner"
    mapping = ai_settings().plan_map
    best = "free"
    for group in groups:
        plan = mapping.get(group)
        if plan not in PLAN_RANK or plan == "owner":
            continue
        if PLAN_RANK[plan] > PLAN_RANK[best]:
            best = plan
    return best


def decode_header_value(value: str | None) -> str | None:
    """还原被按 latin-1 解码的 UTF-8 头值。

    ASGI 服务器把头值字节按 latin-1 解成 str，Authentik 传来的中文（UTF-8 字节）
    因此变成乱码。能无损还原成合法 UTF-8 时就还原，否则原样返回。
    """
    if value is None:
        return None
    try:
        raw = value.encode("latin-1")
    except UnicodeEncodeError:
        return value
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return value


def header_identity(request: Request) -> tuple[str, str | None, str | None, str | None, list[str]]:
    uid = request.headers.get("X-Authentik-Uid")
    if not uid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing_identity")
    return (
        uid,
        decode_header_value(request.headers.get("X-Authentik-Username")),
        decode_header_value(request.headers.get("X-Authentik-Email")),
        decode_header_value(request.headers.get("X-Authentik-Name")),
        parse_groups(decode_header_value(request.headers.get("X-Authentik-Groups"))),
    )


LOGIN_TOUCH_INTERVAL = timedelta(minutes=5)


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


async def _upsert_user(
    db: AsyncSession,
    uid: str,
    username: str | None,
    email: str | None,
    name: str | None,
    role: str,
    plan: str,
) -> User:
    user = (await db.execute(select(User).where(User.authentik_uid == uid))).scalar_one_or_none()
    if user is None:
        user = User(
            authentik_uid=uid,
            username=username,
            email=email,
            name=name,
            role=role,
            plan=plan,
            last_login_at=datetime.now(timezone.utc),
        )
        db.add(user)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            user = (await db.execute(select(User).where(User.authentik_uid == uid))).scalar_one()
        else:
            await db.refresh(user)
        return user
    now = datetime.now(timezone.utc)
    previous_plan = await effective_plan(db, user.id, user.plan or "free")
    identity_changed = False
    for attribute, value in (
        ("username", username),
        ("email", email),
        ("name", name),
        ("role", role),
    ):
        if getattr(user, attribute) != value:
            setattr(user, attribute, value)
            identity_changed = True
    plan_changed = user.plan != plan
    if plan_changed:
        user.plan = plan
    login_due = (
        user.last_login_at is None
        or now - _as_utc(user.last_login_at) >= LOGIN_TOUCH_INTERVAL
    )
    if login_due:
        user.last_login_at = now
    merged = await effective_plan(db, user.id, plan)
    budget_changed = previous_plan != merged
    if budget_changed:
        await sync_plan_budget(db, user.id, previous_plan, merged)
    if identity_changed or plan_changed or login_due or budget_changed:
        await db.commit()
        await db.refresh(user)
    return user


async def _user_from_session(request: Request, db: AsyncSession) -> CurrentUser | None:
    sid = request.cookies.get(settings.cookie_name)
    if not sid:
        return None
    data = await get_session_store().load(sid, session_ttl())
    if not data:
        return None
    user = await db.get(User, data.get("user_id"))
    if user is None:
        return None
    groups = list(data.get("authentik_groups") or [])
    plan = await effective_plan(db, user.id, user.plan or "free")
    return CurrentUser(
        id=user.id,
        authentik_uid=user.authentik_uid,
        username=user.username,
        email=user.email,
        name=user.name,
        role=user.role,
        groups=groups,
        plan=plan,
    )


async def get_current_user(request: Request, db: AsyncSession = Depends(get_db)) -> CurrentUser:
    if not settings.trusted_header:
        user = await _user_from_session(request, db)
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing_session")
        return user

    uid, username, email, name, groups = header_identity(request)
    role = role_from_groups(groups)
    plan = plan_from_groups(groups, role)
    user = await _upsert_user(db, uid, username, email, name, role, plan)
    sid = request.cookies.get(settings.cookie_name)
    if sid:
        await get_session_store().load(sid, session_ttl())
    plan = await effective_plan(db, user.id, plan)
    return CurrentUser(
        id=user.id,
        authentik_uid=user.authentik_uid,
        username=user.username,
        email=user.email,
        name=user.name,
        role=user.role,
        groups=groups,
        plan=plan,
    )


async def require_owner(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if not user.is_owner:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="owner_required")
    return user


async def require_self(
    user_id: int,
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    if not user.is_owner and user.id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="forbidden")
    return user


def apply_user_scope(stmt: Select, model: type, user: CurrentUser) -> Select:
    column = getattr(model, "user_id", None)
    if column is None:
        raise ValueError("model has no user_id column")
    if user.id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing_identity")
    return stmt.where(column == user.id)


def apply_cursor(stmt: Select, model: type, cursor: str | None, limit: int) -> Select:
    if cursor:
        try:
            cursor_id = int(cursor)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="invalid_cursor") from exc
        stmt = stmt.where(model.id > cursor_id)
    return stmt.order_by(model.id).limit(min(max(limit, 1), 100))
