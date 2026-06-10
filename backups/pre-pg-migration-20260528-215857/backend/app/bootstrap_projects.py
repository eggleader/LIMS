from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Project
from app.services.project_service import create_project

DEFAULT_PROJECT_NAME = "厦大候鸟项目"


async def ensure_default_project(db: AsyncSession) -> Project:
    r = await db.execute(select(Project).where(Project.name == DEFAULT_PROJECT_NAME))
    p = r.scalar_one_or_none()
    if p:
        return p
    return await create_project(db, DEFAULT_PROJECT_NAME, "系统默认示例项目")
