"""普通用户 / 只读用户：默认可查看全部项目。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project, User, UserProjectGrant
from app.services.permission_service import ROLE_USER, ROLE_VIEWER, normalize_role


async def ensure_view_grants_for_user(
    db: AsyncSession,
    user_id: str,
    role: str | None,
) -> None:
    """为 user/viewer 确保对每个项目至少有 can_view（不削弱已有更高权限）。"""
    r = normalize_role(role)
    if r not in (ROLE_USER, ROLE_VIEWER):
        return
    projects_r = await db.execute(select(Project))
    projects = list(projects_r.scalars().all())
    if not projects:
        return
    for project in projects:
        existing_r = await db.execute(
            select(UserProjectGrant).where(
                UserProjectGrant.user_id == user_id,
                UserProjectGrant.project_id == project.id,
            )
        )
        existing = existing_r.scalar_one_or_none()
        if existing:
            if not existing.can_view:
                existing.can_view = True
            continue
        db.add(
            UserProjectGrant(
                user_id=user_id,
                project_id=project.id,
                can_view=True,
                can_import=False,
                can_edit=False,
                can_delete=False,
            )
        )


async def ensure_default_grants(db: AsyncSession) -> None:
    """启动时为全部 user/viewer 补齐各项目查看权限。"""
    users_r = await db.execute(select(User))
    for user in users_r.scalars().all():
        await ensure_view_grants_for_user(db, user.id, user.role)


async def ensure_view_grants_for_new_project(db: AsyncSession, project_id: str) -> None:
    """新建项目后，为所有 user/viewer 自动添加查看权限。"""
    users_r = await db.execute(select(User))
    for user in users_r.scalars().all():
        role = normalize_role(user.role)
        if role not in (ROLE_USER, ROLE_VIEWER):
            continue
        existing_r = await db.execute(
            select(UserProjectGrant).where(
                UserProjectGrant.user_id == user.id,
                UserProjectGrant.project_id == project_id,
            )
        )
        if existing_r.scalar_one_or_none():
            continue
        is_viewer = role == ROLE_VIEWER
        db.add(
            UserProjectGrant(
                user_id=user.id,
                project_id=project_id,
                can_view=True,
                can_import=False,
                can_edit=False,
                can_delete=False,
            )
        )
