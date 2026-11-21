import logging

from app.core.config import settings

logger = logging.getLogger(__name__)


def log_startup_warnings() -> None:
    if not settings.redis_url:
        logger.warning(
            "startup_check: redis_url 未配置，会话/幂等/限流降级为进程内存，多副本部署不可用"
        )
    if settings.trusted_header and not settings.cookie_secure:
        logger.info("startup_check: trusted_header 开启且 cookie_secure=False，生产环境应配置 secure cookie")
