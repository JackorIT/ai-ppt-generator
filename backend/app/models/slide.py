"""页面实体：大纲中每一页对应的正式内容，也是在线编辑与 PPTX 导出的数据源。"""

import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

# 页面生成状态：pending=待生成；generating=生成中；ready=已完成；failed=生成失败
SlideStatus = Literal["pending", "generating", "ready", "failed"]


class Slide(Base):
    """一页正式内容。

    以大纲页 id 作为幂等键：重试、断点恢复和重复入队都落到同一行，
    不会因为再跑一次任务就多出一页。
    """

    __tablename__ = "slides"
    # 同一项目内大纲页 id 唯一，保证重复生成不会产生重复页面
    __table_args__ = (
        UniqueConstraint("project_id", "outline_page_id", name="uq_slides_project_outline_page"),
    )

    # 页面记录主键
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # 所属项目：删除项目时一并删除
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # 对应的大纲页 id：生成任务的幂等键（与 project_id 组成唯一约束）
    outline_page_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    # 页面在项目中的顺序，列表和导出都按它排列
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    # 布局预设 ID，对应 shared/layouts 目录下的 JSON 文件
    layout_id: Mapped[str] = mapped_column(String(50), nullable=False)
    # 本页使用的排版模式：fixed=槽位布局；flex=布局树，可与项目默认值不同
    layout_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="flex")
    # flex 模式下的布局树 JSON（容器嵌套、尺寸比例等）；fixed 模式为空
    layout_tree: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # 大纲标题先行落库，页面还没生成时进度列表也能显示这一页是什么
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # 本页生成状态，取值见 SlideStatus
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")

    # 内容块列表 JSON：文本框、表格、图表、图片等，Web 预览和 PPTX 导出共用
    blocks: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, default=list)
    # 演讲者备注，导出时写入 PPTX 的备注区
    speaker_notes: Mapped[str | None] = mapped_column(Text)
    # 质量检查结果（error / warning 列表）：error 阻断导出，warning 仅提醒
    issues: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, default=list)
    # 生成失败时的错误信息
    error: Mapped[str | None] = mapped_column(Text)

    # 乐观锁：AI 局部修改与人工编辑提交时带上它，不一致即判冲突
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    # 创建时间
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # 最近修改时间
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # 反向关联到所属项目
    project: Mapped["Project"] = relationship(back_populates="slides")  # noqa: F821
