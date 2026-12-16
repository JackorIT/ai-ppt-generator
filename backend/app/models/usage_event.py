"""访问统计实体：把线上访问与使用行为落库，供管理员页汇总，不依赖 Redis 的短时快照。"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class UsageEvent(Base):
    """一次访问或使用事件。

    事件类型：visit=打开页面；outline_generate=发起大纲生成；
    deck_generate=发起页面生成；export=成功导出 PPTX。
    """

    __tablename__ = "usage_events"

    # 事件主键
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    # 事件类型，取值见类文档字符串
    type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    # 浏览器本地生成的匿名标识，只用于去重统计独立访客，不记录 IP
    visitor_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # 关联登录用户：匿名访问为空；用户被删除时置空，保留历史事件
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    # 事件发生时间，由数据库生成（带时区），按天统计趋势时用到
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )
