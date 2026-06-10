"""为普通用户初始化默认项目授权。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project, User, UserProjectGrant
from app.services.permission_service import ROLE_USER, ROLE_VIEWER, normalize_role

DEFAULT_PROJECT_NAME = "厦大候鸟项目"


async def ensure_default_grants(db: AsyncSession) -> None:
    r = await db.execute(select(Project).where(Project.name == DEFAULT_PROJECT_NAME))
    project = r.scalar_one_or_none()
    if not project:
        return

    users_r = await db.execute(select(User))
    for user in users_r.scalars().all():
        role = normalize_role(user.role)
        if role not in (ROLE_USER, ROLE_VIEWER):
            continue
        existing = await db.execute(
            select(UserProjectGrant).where(
                UserProjectGrant.user_id == user.id,
                UserProjectGrant.project_id == project.id,
            )
        )
        if existing.scalar_one_or_none():
            continue
        is_viewer = role == ROLE_VIEWER
        db.add(
            UserProjectGrant(
                user_id=user.id,
                project_id=project.id,
                can_view=True,
                can_import=not is_viewer,
                can_edit=not is_viewer,
                can_delete=False,
            )
        )
