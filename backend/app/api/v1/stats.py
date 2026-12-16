import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_admin_user
from app.core.db import get_session
from app.core.security import decode_access_token
from app.models.usage_event import UsageEvent
from app.models.user import User
from app.schemas.stats import DailyUsage, RecentUsage, UsageSummary, VisitAccepted, VisitRequest
from app.services.usage import record_event

router = APIRouter(prefix="/stats", tags=["stats"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AdminUser = Annotated[User, Depends(get_admin_user)]


@router.post("/visit", response_model=VisitAccepted)
async def record_visit(body: VisitRequest, request: Request, session: SessionDep) -> VisitAccepted:
    """匿名访问心跳：前端每个浏览器标签页首次打开时上报一次，不记录 IP。"""
    user_id: uuid.UUID | None = None
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        subject = decode_access_token(authorization[7:].strip())
        if subject is not None:
            try:
                user_id = uuid.UUID(subject)
            except ValueError:
                user_id = None

    await record_event(session, "visit", user_id=user_id, visitor_id=body.visitor_id)
    await session.commit()
    return VisitAccepted()


@router.get("/summary", response_model=UsageSummary)
async def usage_summary(
    _admin: AdminUser,
    session: SessionDep,
    days: Annotated[int, Query(ge=1, le=90)] = 30,
) -> UsageSummary:
    """管理员页数据：累计访问、独立访客、注册/活跃用户、生成/导出次数与每日趋势。"""
    type_rows = (
        await session.execute(select(UsageEvent.type, func.count()).group_by(UsageEvent.type))
    ).all()
    counts: dict[str, int] = {row_type: int(total) for row_type, total in type_rows}

    unique_visitors = (
        await session.execute(
            select(func.count(func.distinct(UsageEvent.visitor_id))).where(
                UsageEvent.type == "visit",
                UsageEvent.visitor_id.is_not(None),
            )
        )
    ).scalar_one()
    registered_users = (await session.execute(select(func.count()).select_from(User))).scalar_one()
    active_users = (
        await session.execute(
            select(func.count(func.distinct(UsageEvent.user_id))).where(
                UsageEvent.user_id.is_not(None)
            )
        )
    ).scalar_one()

    today = datetime.now(UTC).date()
    first_day = today - timedelta(days=days - 1)
    daily_rows = (
        await session.execute(
            select(func.date(UsageEvent.created_at), UsageEvent.type, func.count())
            .where(UsageEvent.created_at >= first_day)
            .group_by(func.date(UsageEvent.created_at), UsageEvent.type)
        )
    ).all()
    by_day: dict[date, dict[str, int]] = {}
    for day, event_type, total in daily_rows:
        by_day.setdefault(day, {})[str(event_type)] = int(total)

    daily: list[DailyUsage] = []
    for offset in range(days):
        day = first_day + timedelta(days=offset)
        bucket = by_day.get(day, {})
        daily.append(
            DailyUsage(
                date=day.isoformat(),
                visits=bucket.get("visit", 0),
                generations=bucket.get("outline_generate", 0)
                + bucket.get("deck_generate", 0),
                exports=bucket.get("export", 0),
            )
        )

    recent_rows = (
        await session.execute(
            select(UsageEvent.type, UsageEvent.created_at, User.email)
            .outerjoin(User, User.id == UsageEvent.user_id)
            .order_by(UsageEvent.created_at.desc())
            .limit(10)
        )
    ).all()
    recent = [
        RecentUsage(type=event_type, created_at=created_at, user_email=email)
        for event_type, created_at, email in recent_rows
    ]

    return UsageSummary(
        days=days,
        total_visits=counts.get("visit", 0),
        unique_visitors=int(unique_visitors),
        registered_users=int(registered_users),
        active_users=int(active_users),
        outline_generations=counts.get("outline_generate", 0),
        deck_generations=counts.get("deck_generate", 0),
        exports=counts.get("export", 0),
        daily=daily,
        recent=recent,
    )
