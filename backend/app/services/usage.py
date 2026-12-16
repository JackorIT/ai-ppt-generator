import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.usage_event import UsageEvent


async def record_event(
    session: AsyncSession,
    event_type: str,
    *,
    user_id: uuid.UUID | None = None,
    visitor_id: str | None = None,
) -> None:
    """把一次访问或使用事件落库；调用方负责 commit。"""
    session.add(UsageEvent(type=event_type, user_id=user_id, visitor_id=visitor_id))
