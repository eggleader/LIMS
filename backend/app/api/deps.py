"""路由层权限依赖。"""

from __future__ import annotations

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_db
from app.models import BrmsSample, DcslimsSequencingRun, LabExperimentRecord, User, ZblimsExtraction
from app.services.permission_service import (
    can_access_project,
    is_global_data_admin,
    list_accessible_project_ids,
    normalize_role,
    require_project_access,
)

MODULE_MODEL = {
    "brms": BrmsSample,
    "zblims": ZblimsExtraction,
    "dcslims": DcslimsSequencingRun,
    "labexp": LabExperimentRecord,
}


async def require_root(user: User = Depends(get_current_user)) -> User:
    if normalize_role(user.role) != "root":
        raise HTTPException(403, "需要 root 系统管理员权限")
    if not user.is_active:
        raise HTTPException(403, "账号已停用")
    return user


async def require_system_manager(user: User = Depends(get_current_user)) -> User:
    """root 或 admin：项目管理等。"""
    if normalize_role(user.role) not in ("root", "admin"):
        raise HTTPException(403, "需要系统管理员权限")
    if not user.is_active:
        raise HTTPException(403, "账号已停用")
    return user


async def require_data_admin(user: User = Depends(get_current_user)) -> User:
    """全局数据管理员（兼容旧 require_admin）。"""
    if not is_global_data_admin(user):
        raise HTTPException(403, "需要管理员权限")
    if not user.is_active:
        raise HTTPException(403, "账号已停用")
    return user


async def get_allowed_project_ids(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[str] | None:
    if not user.is_active:
        raise HTTPException(403, "账号已停用")
    return await list_accessible_project_ids(db, user)


def filter_stmt_by_projects(stmt, model, allowed_ids: list[str] | None):
    if allowed_ids is None:
        return stmt
    if not allowed_ids:
        return stmt.where(False)
    return stmt.where(model.project_id.in_(allowed_ids))


async def ensure_records_permission(
    db: AsyncSession,
    user: User,
    module: str,
    record_ids: list[str],
    action: str,
) -> None:
    if not user.is_active:
        raise HTTPException(403, "账号已停用")
    if is_global_data_admin(user):
        return
    model = MODULE_MODEL.get(module)
    if not model:
        raise HTTPException(400, "未知模块")
    r = await db.execute(select(model).where(model.id.in_(record_ids)))
    records = r.scalars().all()
    if len(records) != len(set(record_ids)):
        raise HTTPException(404, "部分记录不存在")
    for rec in records:
        pid = getattr(rec, "project_id", None)
        if not await can_access_project(db, user, pid, action):
            raise HTTPException(403, f"无记录所属项目的「{action}」权限")


async def ensure_project_import(
    db: AsyncSession,
    user: User,
    project_id: str | None,
    project_name: str | None = None,
) -> None:
    from app.services.project_service import resolve_project

    project = await resolve_project(db, project_id, project_name, create_if_missing=False)
    await require_project_access(db, user, project.id, "import")
