"""项目相关实体：一份 PPT 项目 = 输入材料 + 一份大纲 + 若干页面。"""

import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

# 项目整体进度：draft=草稿；outline_ready=大纲已确认，可生成页面；
# generating=页面生成中；ready=全部页面生成完成
ProjectStatus = Literal["draft", "outline_ready", "generating", "ready"]
# 输入材料来源：topic=一句主题；text=粘贴的长文本；document=上传的文档
SourceKind = Literal["topic", "text", "document"]


class Project(Base):
    """一份 PPT 项目，是生成任务与在线编辑的顶层容器。

    归属用户；一个项目下有多份输入材料、一份大纲和多页内容。
    同一用户的历史项目在「我的 PPT」列表中可反复打开，数据不会因退出登录而丢失。
    """

    __tablename__ = "projects"

    # 项目主键
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # 所属用户：删除用户时连带删除其项目，避免留下无主数据
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # 项目标题：列表卡片显示，导出 PPTX 时作为文件名
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # 目标受众，可为空（为空时不作为生成条件）
    audience: Mapped[str | None] = mapped_column(String(100))
    # 文案语气，例如 professional / casual
    tone: Mapped[str] = mapped_column(String(32), nullable=False)
    # 目标页数，生成的大纲页数必须与之相等
    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    # 主题预设 ID，对应 shared/themes 目录下的 JSON 文件
    theme_id: Mapped[str] = mapped_column(String(50), nullable=False)
    # 相对 theme_id 预设的局部覆盖；空对象表示纯预设
    theme_overrides: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # fixed=槽位布局；flex=布局树（新项目默认）
    layout_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="flex")
    # 整份文字量：concise / medium / detailed
    content_density: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    # 项目进度，取值见 ProjectStatus
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")

    # 项目创建时间
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # 最近修改时间，列表按它倒序排列；每次更新自动刷新
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # 输入材料列表：按创建时间排序，删除项目时一并删除
    sources: Mapped[list["ProjectSource"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="ProjectSource.created_at",
        lazy="selectin",
    )
    # 大纲：每个项目最多一条，随项目一起加载
    outline: Mapped["ProjectOutline | None"] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        lazy="selectin",
        uselist=False,
    )
    # 页面列表：按 position 排序，删除项目时一并删除
    slides: Mapped[list["Slide"]] = relationship(  # noqa: F821
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="Slide.position",
    )


class ProjectSource(Base):
    """项目的一份输入材料：一句主题、一段长文本，或一个上传的文档。"""

    __tablename__ = "project_sources"

    # 材料记录主键
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # 所属项目：删除项目时一并删除
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # 材料来源类型，取值见 SourceKind
    kind: Mapped[str] = mapped_column(String(16), nullable=False)

    # 上传文件的原始文件名；主题/长文本输入为空
    filename: Mapped[str | None] = mapped_column(String(255))
    # 上传文件的 MIME 类型，例如 application/pdf
    content_type: Mapped[str | None] = mapped_column(String(128))
    # 上传文件的原始字节数
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    # 原始文件在对象存储中的键，纯文本输入为空
    storage_key: Mapped[str | None] = mapped_column(String(512))

    # 解析出的小节列表。结构随解析器演进，用 JSONB 存避免频繁改表；
    # 而项目本身的字段要参与筛选与排序，因此仍用独立列。
    sections: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, default=list)
    # 文档解析过程中的警告，例如部分内容无法识别
    warnings: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    # 解析出的正文字符数；为 0 时不能用于生成大纲
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # 材料上传时间
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # 反向关联到所属项目
    project: Mapped[Project] = relationship(back_populates="sources")


class ProjectOutline(Base):
    """每个项目唯一一条的大纲记录。

    生成阶段保存任务状态；生成完成后保存可编辑的页面大纲（标题、页面目标、要点等），
    用户确认后才进入逐页生成环节。
    """

    __tablename__ = "project_outlines"
    # 唯一约束：一个项目只有一条大纲，再次生成是覆盖更新而不是新增
    __table_args__ = (UniqueConstraint("project_id", name="uq_project_outlines_project_id"),)

    # 大纲记录主键
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # 所属项目：删除项目时一并删除
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    # 大纲状态：generating=生成中；draft=可编辑草稿；confirmed=已确认；failed=生成失败
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="generating")
    # 大纲页面列表 JSON：每页的标题、要点、布局等，编辑时整体替换
    pages: Mapped[list[dict]] = mapped_column(JSONB, nullable=False, default=list)
    # 乐观锁版本号：保存时带上它，版本不一致说明别人改过，需要刷新
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # ARQ 任务 ID，用于定位后台生成任务
    job_id: Mapped[str | None] = mapped_column(String(100))
    # 输入材料的内容签名（哈希）：材料变化后需要重新生成大纲
    input_signature: Mapped[str | None] = mapped_column(String(64))
    # 生成失败时的错误信息
    error: Mapped[str | None] = mapped_column(Text)
    # 创建时间
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # 最近编辑时间
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # 反向关联到所属项目
    project: Mapped[Project] = relationship(back_populates="outline")
