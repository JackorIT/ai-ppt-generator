import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.db import async_session_factory
from app.core.security import hash_password
from app.models.user import User

logger = logging.getLogger(__name__)


async def ensure_admin_user(email: str, password: str) -> None:
    """幂等创建管理员账号；已存在时不覆盖用户自己改过的密码。"""
    email = email.strip().lower()
    async with async_session_factory() as session:
        existing = await session.execute(select(User).where(User.email == email))
        if existing.scalar_one_or_none() is not None:
            return

        session.add(
            User(
                email=email,
                password_hash=hash_password(password),
                is_admin=True,
            )
        )
        try:
            await session.commit()
            logger.info("已创建管理员账号 %s", email)
        except IntegrityError:
            # 并发启动时另一个进程已创建，属于预期情况
            await session.rollback()
