import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import api_router
from app.core.bootstrap import ensure_admin_user
from app.core.config import get_settings
from app.core.queue import close_arq_pool
from app.core.redis import close_redis, get_redis

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # 启动时预热 Redis 连接池；退出时关闭，避免连接泄漏
    get_redis()
    settings = get_settings()
    try:
        # 迁移尚未执行时表不存在，不能因此让 API 起不来（否则无法执行迁移）
        await ensure_admin_user(settings.admin_email, settings.admin_password)
    except Exception:
        logger.exception("初始化管理员账号失败，请确认数据库迁移已执行")
    yield
    await close_arq_pool()
    await close_redis()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="AI PPT Generator API", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)
    return app


app = create_app()
