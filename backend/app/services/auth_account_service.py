"""用户自助注册与改密。"""

from __future__ import annotations

import re

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import hash_password, verify_password
from app.config import settings
from app.models import User
from app.services.bootstrap_grants import ensure_view_grants_for_user
from app.services.permission_service import ROLE_USER, normalize_role

_RESERVED_USERNAMES = frozenset({"root", "admin", "system", "administrator"})
_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_\-\u4e00-\u9fff]{2,64}$")


def _normalize_email(email: str | None) -> str | None:
    if not email:
        return None
    e = email.strip().lower()
    return e or None


def _validate_username(username: str) -> str:
    name = username.strip()
    if not _USERNAME_RE.match(name):
        raise HTTPException(400, "用户名仅支持字母、数字、下划线、连字符及中文，长度 2–64")
    if name.lower() in _RESERVED_USERNAMES:
        raise HTTPException(400, "该用户名为系统保留，请更换")
    return name


async def register_user(
    db: AsyncSession,
    *,
    username: str,
    password: str,
    full_name: str | None = None,
    email: str | None = None,
) -> User:
    if not getattr(settings, "allow_self_registration", True):
        raise HTTPException(403, "当前未开放自助注册，请联系管理员")
    name = _validate_username(username)
    existing = await db.execute(select(User).where(User.username == name))
    if existing.scalar_one_or_none():
        raise HTTPException(409, f"用户名已存在: {name}")
    email_norm = _normalize_email(email)
    if email_norm:
        dup = await db.execute(select(User).where(User.email == email_norm))
        if dup.scalar_one_or_none():
            raise HTTPException(409, f"邮箱已被使用: {email_norm}")
    u = User(
        username=name,
        password_hash=hash_password(password),
        full_name=(full_name or name).strip(),
        email=email_norm,
        role=ROLE_USER,
        is_active=True,
    )
    db.add(u)
    await db.flush()
    await ensure_view_grants_for_user(db, u.id, u.role)
    return u


async def change_password(
    db: AsyncSession,
    user: User,
    *,
    current_password: str,
    new_password: str,
) -> None:
    if not verify_password(current_password, user.password_hash):
        raise HTTPException(400, "当前密码不正确")
    if current_password == new_password:
        raise HTTPException(400, "新密码不能与当前密码相同")
    user.password_hash = hash_password(new_password)
