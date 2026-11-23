from app.main import app
from app.routers import courseware as courseware_router
from app.routers import library as library_router


def _include(router, prefix: str, marker: str) -> None:
    if any(getattr(route, "path", "").startswith(marker) for route in app.routes):
        return
    app.include_router(router, prefix=prefix)


_include(library_router.router, "/api/v1", "/api/v1/me/library")
_include(courseware_router.router, "/api/v1", "/api/v1/courseware")
