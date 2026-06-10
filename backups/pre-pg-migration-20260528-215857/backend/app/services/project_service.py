from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project

PROJECT_COLORS = [
    "#1a5fb4",
    "#e6a23c",
    "#67c23a",
    "#f56c6c",
    "#9b59b6",
    "#00bcd4",
    "#ff7043",
    "#5e5ce6",
]


def _project_dict(p: Project) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "description": p.description,
        "color": p.color,
        "created_at": p.created_at.isoformat(),
    }


async def list_projects(db: AsyncSession) -> list[dict]:
    r = await db.execute(select(Project).order_by(Project.name))
    return [_project_dict(p) for p in r.scalars().all()]


async def get_project(db: AsyncSession, project_id: str) -> Project | None:
    r = await db.execute(select(Project).where(Project.id == project_id))
    return r.scalar_one_or_none()


async def create_project(
    db: AsyncSession, name: str, description: str | None = None, color: str | None = None
) -> Project:
    name = name.strip()
    if not name:
        raise HTTPException(400, "项目名称不能为空")
    existing = await db.execute(select(Project).where(Project.name == name))
    if existing.scalar_one_or_none():
        raise HTTPException(409, f"项目已存在: {name}")
    count = len((await db.execute(select(Project.id))).all())
    p = Project(
        name=name,
        description=description,
        color=color or PROJECT_COLORS[count % len(PROJECT_COLORS)],
    )
    db.add(p)
    await db.flush()
    from app.services.bootstrap_grants import ensure_view_grants_for_new_project

    await ensure_view_grants_for_new_project(db, p.id)
    return p


async def resolve_project(
    db: AsyncSession,
    project_id: str | None = None,
    project_name: str | None = None,
    create_if_missing: bool = True,
) -> Project:
    if project_id:
        p = await get_project(db, project_id)
        if not p:
            raise HTTPException(404, "项目不存在")
        return p
    if project_name:
        name = project_name.strip()
        r = await db.execute(select(Project).where(Project.name == name))
        p = r.scalar_one_or_none()
        if p:
            return p
        if create_if_missing:
            return await create_project(db, name)
        raise HTTPException(404, f"项目不存在: {name}")
    raise HTTPException(400, "请选择或新建项目")


def period_bounds(period: str, year: int, month: int | None = None) -> tuple[datetime, datetime]:
    if period == "month" and month:
        start = datetime(year, month, 1)
        if month == 12:
            end = datetime(year + 1, 1, 1)
        else:
            end = datetime(year, month + 1, 1)
        return start, end
    start = datetime(year, 1, 1)
    end = datetime(year + 1, 1, 1)
    return start, end
