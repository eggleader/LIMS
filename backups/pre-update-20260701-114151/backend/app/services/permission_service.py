"""角色与项目级权限。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project, User, UserProjectGrant

ROLE_ROOT = "root"
ROLE_ADMIN = "admin"
ROLE_USER = "user"
ROLE_VIEWER = "viewer"

# 兼容旧角色名
ROLE_ALIASES = {
    "project_owner": ROLE_USER,
    "experimenter": ROLE_USER,
}


def normalize_role(role: str | None) -> str:
    r = (role or ROLE_USER).strip()
    return ROLE_ALIASES.get(r, r)


def is_root(user: User) -> bool:
    return normalize_role(user.role) == ROLE_ROOT


def is_admin(user: User) -> bool:
    return normalize_role(user.role) == ROLE_ADMIN


def is_global_data_admin(user: User) -> bool:
    """超级用户（root / admin）：可操作全部项目数据、管理任意导入批次。"""
    r = normalize_role(user.role)
    return r in (ROLE_ROOT, ROLE_ADMIN)


def can_revoke_any_import_log(user: User) -> bool:
    """不受 3 天限制，可撤回任意用户上传的批次。"""
    return is_global_data_admin(user)


async def get_grant(
    db: AsyncSession, user_id: str, project_id: str
) -> UserProjectGrant | None:
    r = await db.execute(
        select(UserProjectGrant).where(
            UserProjectGrant.user_id == user_id,
            UserProjectGrant.project_id == project_id,
        )
    )
    return r.scalar_one_or_none()


async def list_accessible_project_ids(db: AsyncSession, user: User) -> list[str] | None:
    """None 表示可访问全部项目（用于列表/统计筛选）。root/admin 全权限；user/viewer 默认可查看全部。"""
    if is_global_data_admin(user):
        return None
    role = normalize_role(user.role)
    if role in (ROLE_USER, ROLE_VIEWER):
        return None
    r = await db.execute(
        select(UserProjectGrant.project_id).where(
            UserProjectGrant.user_id == user.id,
            UserProjectGrant.can_view == True,
        )
    )
    return [row[0] for row in r.all()]


async def can_access_project(
    db: AsyncSession, user: User, project_id: str | None, action: str = "view"
) -> bool:
    if not user.is_active:
        return False
    if not project_id:
        return is_global_data_admin(user)
    if is_global_data_admin(user):
        return True
    role = normalize_role(user.role)
    if action == "view" and role in (ROLE_USER, ROLE_VIEWER):
        return True
    grant = await get_grant(db, user.id, project_id)
    if not grant:
        return False
    if action == "view":
        return grant.can_view
    if action == "import":
        return grant.can_import
    if action == "edit":
        return grant.can_edit
    if action == "delete":
        return grant.can_delete
    return False


async def require_project_access(
    db: AsyncSession, user: User, project_id: str | None, action: str = "view"
) -> None:
    from fastapi import HTTPException

    if not await can_access_project(db, user, project_id, action):
        raise HTTPException(403, f"无该项目「{action}」权限")


def user_profile_dict(user: User, project_ids: list[str] | None = None) -> dict:
    role = normalize_role(user.role)
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role": role,
        "email": user.email,
        "is_active": user.is_active,
        "is_root": role == ROLE_ROOT,
        "is_admin": role == ROLE_ADMIN,
        "is_global_data_admin": role in (ROLE_ROOT, ROLE_ADMIN),
        "can_manage_users": role == ROLE_ROOT,
        "can_manage_system": role in (ROLE_ROOT, ROLE_ADMIN),
        "project_ids": project_ids,
    }
