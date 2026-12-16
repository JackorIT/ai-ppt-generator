"""用户表：登录账号、权限标记与注册时间。密码只保存哈希，永不保存明文。"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class User(Base):
    """一个可登录的账号。管理员账号由应用启动时幂等创建，见 core/bootstrap.py。"""

    __tablename__ = "users"

    # 主键：UUID 由应用生成，不依赖数据库自增
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    # 登录邮箱：唯一索引，注册与登录时统一去掉空格并转小写
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    # Argon2 密码哈希，校验时用 pwdlib 的 verify_password
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    # 是否管理员：true 可进入访问统计后台（/api/v1/stats/summary）
    is_admin: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=func.false(),
        nullable=False,
    )
    # 注册时间，由数据库生成（带时区）
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
