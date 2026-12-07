from contextlib import asynccontextmanager, suppress

import asyncio
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.ai import providers, registry
from app.ai.gateway import drain_settles
from app.core.config import settings
from app.core.errors import error_body, install_error_handlers
from app.core.idempotency import IdempotencyInProgress, IdempotencyUnavailable
from app.core.idempotency_middleware import IdempotencyMiddleware
from app.core.startup_checks import log_startup_warnings
from app.db.base import Base
from app.db.engine import SessionLocal, engine
from app.workers import worker_loop
from app.models import Attempt, ContentItem, Job, KnowledgePoint, Mastery, Misconception
from app.models import ReviewTask, Rubric, User, UserProfile, VocabState, Word
from app.models import WritingFeedback, WritingVersion, WritingWork
from app.models import CoachMessage, CoachSession
from app.models import AdminAuditLog
from app.models.ai import AiApiKey, AiModel, AiProvider, AiQuota, AiUsageLog
from app.models.asset import Asset
from app.models.library import Courseware, LibraryResource
from app.models.redeem import RedeemCode, Redemption, UserPlanGrant
from app.services.math_intake import MathIntakeError
from app.services.math_intake_ai import MathIntakeAIError
from app.services.web_fetch import WebFetchError
from app.routers import (
    account,
    admin,
    admin_ai,
    admin_library,
    admin_resources,
    admin_references,
    ai,
    assets,
    auth,
    chinese,
    coach,
    courseware,
    english,
    jobs,
    library,
    math,
    math_bank,
    math_intake,
    math_intake_support,
    math_lab,
    memory,
    profile,
    references,
    sponsor,
    today,
    voice,
    web_search,
    wenshu,
)

_app_logger = logging.getLogger("app")
if not _app_logger.handlers:
    _app_handler = logging.StreamHandler()
    _app_handler.setFormatter(logging.Formatter("%(levelname)s [%(name)s] %(message)s"))
    _app_logger.addHandler(_app_handler)
    _app_logger.setLevel(logging.INFO)

MODELS = (
    AdminAuditLog,
    AiApiKey,
    AiModel,
    AiProvider,
    AiQuota,
    AiUsageLog,
    Attempt,
    Asset,
    CoachMessage,
    CoachSession,
    ContentItem,
    Courseware,
    Job,
    KnowledgePoint,
    LibraryResource,
    Mastery,
    Misconception,
    RedeemCode,
    Redemption,
    ReviewTask,
    Rubric,
    User,
    UserPlanGrant,
    UserProfile,
    VocabState,
    Word,
    WritingFeedback,
    WritingVersion,
    WritingWork,
)


WORKER_SHUTDOWN_GRACE_S = 5.0
SETTLE_SHUTDOWN_GRACE_S = 3.0


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.schema_auto_create:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    else:
        logging.getLogger(__name__).info("schema_auto_create 已关闭，schema 由 Alembic 管理")
    async with SessionLocal() as db:
        await registry.seed_models(db)
    await providers.validate_provider_configuration()
    log_startup_warnings()
    if not await providers.upstream_configured():
        logging.getLogger(__name__).warning("startup_check: AI 上游未配置，AI 生成/批改/诊断端点将不可用")
    stop = asyncio.Event()
    task = asyncio.create_task(worker_loop(stop=stop))
    app.state.worker_task = task
    try:
        yield
    finally:
        stop.set()
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=WORKER_SHUTDOWN_GRACE_S)
        except TimeoutError:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        except Exception:
            logging.getLogger(__name__).exception("worker loop exited with error")
        finally:
            await drain_settles(timeout=SETTLE_SHUTDOWN_GRACE_S)


app = FastAPI(title="拾级 (The Stairs)", version="0.2.3", lifespan=lifespan)
app.add_middleware(IdempotencyMiddleware)

for router in (auth.router, profile.router, account.router, library.router, courseware.router, today.router, chinese.router, math.router, math_bank.router, math_intake.router, math_intake_support.router, math_lab.router, english.router, jobs.router, assets.router, ai.router, sponsor.router, admin.router, admin_ai.router, admin_library.router, admin_resources.router, admin_references.router, memory.router, coach.router, voice.router, references.router, wenshu.router, web_search.router):
    app.include_router(router, prefix="/api/v1")

install_error_handlers(app)


async def idempotency_error(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, IdempotencyInProgress):
        return JSONResponse(status_code=409, content=error_body("idempotency_in_progress"),
                            headers={"Retry-After": "2"})
    return JSONResponse(status_code=503, content=error_body("idempotency_store_unavailable"))


app.add_exception_handler(IdempotencyInProgress, idempotency_error)
app.add_exception_handler(IdempotencyUnavailable, idempotency_error)


async def intake_error(request: Request, exc: WebFetchError | MathIntakeError | MathIntakeAIError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=error_body(exc.code))


for error_type in (WebFetchError, MathIntakeError, MathIntakeAIError):
    app.add_exception_handler(error_type, intake_error)


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "port": settings.app_port}


@app.get("/readyz")
async def readyz(request: Request) -> JSONResponse:
    from app.core.readiness import check_readiness

    result = await check_readiness(getattr(request.app.state, "worker_task", None))
    return JSONResponse(result, status_code=200 if result["status"] == "ready" else 503,
                        headers={"Cache-Control": "no-store"})
