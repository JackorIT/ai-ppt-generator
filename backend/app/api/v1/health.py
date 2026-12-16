from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from app.core.db import async_session_factory
from app.core.redis import get_redis

router = APIRouter(tags=["health"])

ComponentState = Literal["ok", "down"]


class HealthResponse(BaseModel):
    """显式声明响应模型，让 OpenAPI 产出带字段的 schema。
    前端类型由 OpenAPI 生成，接口若只返回裸 dict，生成结果会退化为 object。"""

    status: Literal["ok"]
    database: ComponentState
    redis: ComponentState


async def _probe_database() -> ComponentState:
    """执行一次 SELECT 1 探测 PostgreSQL 是否可用，异常时返回 down。"""
    try:
        async with async_session_factory() as session:
            await session.execute(text("SELECT 1"))
    except Exception:
        return "down"
    return "ok"


async def _probe_redis() -> ComponentState:
    """执行 PING 探测 Redis 是否可用，异常时返回 down。"""
    try:
        return "ok" if await get_redis().ping() else "down"
    except Exception:
        return "down"


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    # 依赖不可达时接口本身仍算成功，由字段区分，
    # 否则前端无法区分"服务挂了"和"服务在但数据库没起"。
    """服务端健康检查。

    分别探测 PostgreSQL（SELECT 1）与 Redis（PING），返回各组件状态。
    依赖不可达时接口本身仍返回 200，用字段 ok/down 区分，
    这样前端能分辨“服务挂了”和“服务在但依赖没起”。无需鉴权，不写库"""
    return HealthResponse(
        status="ok",
        database=await _probe_database(),
        redis=await _probe_redis(),
    )
