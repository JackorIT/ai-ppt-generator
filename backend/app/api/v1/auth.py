from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_session
from app.core.security import (
    create_access_token,
    dummy_password_hash,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserPublic

router = APIRouter(prefix="/auth", tags=["auth"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]


def _normalize_email(email: str) -> str:
    # 统一小写并去空白，避免同一邮箱因大小写不同被重复注册
    """统一邮箱大小写并去掉首尾空格，避免同一邮箱被重复注册。"""
    return email.strip().lower()


def _token_response(user: User) -> TokenResponse:
    """把用户对象组装成登录/注册响应：签发 JWT 并附用户信息（含管理员标记）。"""
    return TokenResponse(
        access_token=create_access_token(str(user.id)),
        token_type="bearer",
        user=UserPublic.model_validate(user),
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(body: RegisterRequest, session: SessionDep) -> TokenResponse:
    """注册账号并直接签发 JWT，注册成功即处于登录态。

    body: email（自动去空格转小写）、password（8~128 位）。
    副作用：写 users 表，密码只存 Argon2 哈希。
    409：邮箱已存在（先查后插，并用唯一约束兜底并发插入）。公开接口"""
    email = _normalize_email(str(body.email))

    existing = await session.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该邮箱已被注册",
        )

    user = User(email=email, password_hash=hash_password(body.password))
    session.add(user)
    try:
        # 唯一约束兜底：并发下先查后插仍可能撞车
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该邮箱已被注册",
        ) from None

    await session.refresh(user)
    return _token_response(user)


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, session: SessionDep) -> TokenResponse:
    """邮箱密码登录，成功返回 access_token 与用户信息。

    用户不存在时也会对固定假哈希执行一次校验，消除时序侧信道；
    不写库。401：邮箱或密码错误。公开接口"""
    email = _normalize_email(str(body.email))
    result = await session.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    # 用户不存在时也对固定假哈希做一次 verify，消除时序侧信道
    password_hash = user.password_hash if user is not None else dummy_password_hash()
    if not verify_password(body.password, password_hash) or user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="邮箱或密码错误",
        )

    return _token_response(user)


@router.get("/me", response_model=UserPublic)
async def me(current_user: CurrentUser) -> User:
    """返回当前登录用户的信息（含 is_admin 管理员标记）。

    身份来自 Authorization: Bearer <JWT>，由 get_current_user 解析。
    401：未携带 token、token 无效或用户已被删除。只读"""
    return current_user
