from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_system_manager
from app.auth import get_current_user
from app.db import get_db
from app.models import User
from app.services.permission_service import list_accessible_project_ids
from app.services.project_service import _project_dict, create_project, list_projects

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    description: str | None = None
    color: str | None = None


@router.get("")
async def get_projects(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    items = await list_projects(db)
    allowed = await list_accessible_project_ids(db, user)
    if allowed is not None:
        allowed_set = set(allowed)
        items = [p for p in items if p["id"] in allowed_set]
    return {"items": items}


@router.post("")
async def post_project(
    body: ProjectCreate,
    db: AsyncSession = Depends(get_db),
    _mgr: User = Depends(require_system_manager),
):
    p = await create_project(db, body.name, body.description, body.color)
    await db.commit()
    await db.refresh(p)
    return _project_dict(p)
