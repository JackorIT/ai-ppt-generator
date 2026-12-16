from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class VisitRequest(BaseModel):
    visitor_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class VisitAccepted(BaseModel):
    ok: bool = True


class DailyUsage(BaseModel):
    date: str
    visits: int = 0
    generations: int = 0
    exports: int = 0


class RecentUsage(BaseModel):
    type: str
    created_at: datetime
    user_email: str | None = None


class UsageSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    days: int
    total_visits: int
    unique_visitors: int
    registered_users: int
    active_users: int
    outline_generations: int
    deck_generations: int
    exports: int
    daily: list[DailyUsage]
    recent: list[RecentUsage]


class AdminPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
