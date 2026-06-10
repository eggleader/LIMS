from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_root, require_system_manager
from app.db import get_db
from app.models import User
from app.schemas.admin_schemas import (
    ProjectAdminUpdate,
    ProjectGrantItem,
    UserCreate,
    UserGrantsSet,
    UserUpdate,
)
from app.services import admin_service
from app.services.project_service import _project_dict, create_project
from app.services.admin_service import admin_list_projects

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/dashboard")
async def dashboard(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_system_manager),
):
    from sqlalchemy import func, select

    from app.models import BrmsSample, Project, User as U
    from app.services.hub_stats_counts import count_dcs_production_samples, count_zblims_derivatives

    users = (await db.execute(select(func.count()).select_from(U))).scalar() or 0
    projects = (await db.execute(select(func.count()).select_from(Project))).scalar() or 0
    brms = (await db.execute(select(func.count()).select_from(BrmsSample))).scalar() or 0
    zblims = await count_zblims_derivatives(db, None)
    dcslims = await count_dcs_production_samples(db, None)
    return {
        "users": users,
        "projects": projects,
        "records": {"brms": brms, "zblims": zblims, "dcslims": dcslims},
    }


# --- 用户（仅 root）---


@router.get("/users")
async def get_users(db: AsyncSession = Depends(get_db), _root: User = Depends(require_root)):
    return {"items": await admin_service.list_users(db)}


@router.post("/users")
async def post_user(
    body: UserCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_root),
):
    u = await admin_service.create_user(db, body.model_dump(), actor.id)
    await db.commit()
    await db.refresh(u)
    return admin_service._user_dict(u, 0)


@router.patch("/users/{user_id}")
async def patch_user(
    user_id: str,
    body: UserUpdate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_root),
):
    u = await admin_service.update_user(db, user_id, body.model_dump(exclude_unset=True), actor.id)
    await db.commit()
    await db.refresh(u)
    return admin_service._user_dict(u, 0)


@router.delete("/users/{user_id}")
async def remove_user(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_root),
):
    await admin_service.delete_user(db, user_id, actor.id)
    await db.commit()
    return {"ok": True}


@router.get("/users/{user_id}/grants")
async def get_user_grants(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    _root: User = Depends(require_root),
):
    return {"items": await admin_service.list_user_grants(db, user_id)}


@router.put("/users/{user_id}/grants")
async def put_user_grants(
    user_id: str,
    body: UserGrantsSet,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_root),
):
    items = await admin_service.set_user_grants(
        db, user_id, [g.model_dump() for g in body.grants], actor.id
    )
    await db.commit()
    return {"items": items}


@router.get("/permissions/matrix")
async def permissions_matrix(db: AsyncSession = Depends(get_db), _root: User = Depends(require_root)):
    return await admin_service.list_all_grants_matrix(db)


# --- 项目（root + admin）---


@router.get("/projects")
async def admin_projects(
    db: AsyncSession = Depends(get_db),
    _mgr: User = Depends(require_system_manager),
):
    return {"items": await admin_list_projects(db)}


@router.post("/projects")
async def admin_create_project(
    body: dict,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_system_manager),
):
    p = await create_project(db, body["name"], body.get("description"), body.get("color"))
    await admin_service.log_audit(db, actor.id, "project.create", "project", p.id, {"name": p.name})
    await db.commit()
    await db.refresh(p)
    return _project_dict(p)


@router.patch("/projects/{project_id}")
async def admin_patch_project(
    project_id: str,
    body: ProjectAdminUpdate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_system_manager),
):
    p = await admin_service.admin_update_project(
        db, project_id, body.model_dump(exclude_unset=True), actor.id
    )
    await db.commit()
    await db.refresh(p)
    return _project_dict(p)


@router.delete("/projects/{project_id}")
async def admin_remove_project(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_root),
):
    await admin_service.admin_delete_project(db, project_id, actor.id)
    await db.commit()
    return {"ok": True}


# --- 审计（root）---


@router.get("/audit-logs")
async def audit_logs(
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
    _root: User = Depends(require_root),
):
    return {"items": await admin_service.list_audit_logs(db, limit)}
