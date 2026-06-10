from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_db
from app.models import User
from app.services.import_revoke import list_import_logs, revoke_import_log

router = APIRouter(prefix="/api/import-logs", tags=["import-logs"])


@router.get("")
async def get_import_logs(
    module: str | None = None,
    limit: int = 30,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return {"items": await list_import_logs(db, user, module=module, limit=min(limit, 100))}


@router.post("/{log_id}/revoke")
async def revoke_import(
    log_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await revoke_import_log(db, log_id, user)
    await db.commit()
    return result
