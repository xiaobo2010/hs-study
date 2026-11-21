from fastapi import APIRouter, Depends, Request, Response

from app.core.config import settings
from app.core.deps import CurrentUser, get_current_user
from app.core.session import get_session_store, new_session_id, session_ttl
from app.schemas.auth import SessionOut, UserOut
from app.schemas.common import StatusOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/session", response_model=SessionOut)
async def create_session(
    request: Request,
    response: Response,
    user: CurrentUser = Depends(get_current_user),
) -> SessionOut:
    store = get_session_store()
    ttl = session_ttl()
    sid = request.cookies.get(settings.cookie_name)
    existing = await store.load(sid, ttl) if sid else None
    if existing is None or existing.get("user_id") != user.id:
        sid = new_session_id()
    await store.save(
        sid,
        {"user_id": user.id, "role": user.role, "authentik_groups": user.groups},
        ttl,
    )
    response.set_cookie(
        key=settings.cookie_name,
        value=sid,
        max_age=ttl,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path=settings.session_cookie_path,
    )
    return SessionOut(
        user=UserOut(
            id=user.id,
            authentik_uid=user.authentik_uid,
            username=user.username,
            email=user.email,
            name=user.name,
            role=user.role,
        ),
        role=user.role,
        groups=user.groups,
    )


@router.post("/logout", response_model=StatusOut)
async def logout(request: Request, response: Response) -> StatusOut:
    sid = request.cookies.get(settings.cookie_name)
    if sid:
        await get_session_store().drop(sid)
    response.delete_cookie(settings.cookie_name, path=settings.session_cookie_path)
    return StatusOut(status="ok")
