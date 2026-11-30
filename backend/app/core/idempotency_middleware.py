from __future__ import annotations

from app.core.idempotency import bind_request_owner, reset_request_owner


class IdempotencyMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token = bind_request_owner()
        try:
            await self.app(scope, receive, send)
        finally:
            reset_request_owner(token)
