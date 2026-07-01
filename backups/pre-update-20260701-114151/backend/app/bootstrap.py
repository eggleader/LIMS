"""Create default users on first run."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import hash_password, verify_password
from app.models import User

DEFAULT_USERS = [
    ("root", "root123", "系统超级管理员", "root", "root@lims.local"),
    ("admin", "admin123", "平台管理员", "admin", "admin@lims.local"),
    ("guojindan", "guojindan", "郭金旦", "user", "guojindan@lims.local"),
    ("lab", "lab123", "实验员", "user", "lab@lims.local"),
    ("viewer", "view123", "只读用户", "viewer", "viewer@lims.local"),
]


async def ensure_default_users(db: AsyncSession) -> list[User]:
    users: list[User] = []
    for username, password, full_name, role, email in DEFAULT_USERS:
        r = await db.execute(select(User).where(User.username == username))
        user = r.scalar_one_or_none()
        if not user:
            user = User(
                username=username,
                password_hash=hash_password(password),
                full_name=full_name,
                role=role,
                email=email,
                is_active=True,
            )
            db.add(user)
            await db.flush()
        else:
            if username == "root" and user.role != "root":
                user.role = "root"
            # 演示账号：若仍为旧默认密码 lims123，则同步为 guojindan
            if username == "guojindan" and verify_password("lims123", user.password_hash):
                user.password_hash = hash_password("guojindan")
        users.append(user)
    return users
