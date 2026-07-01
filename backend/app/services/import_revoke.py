"""导入批次撤回：普通用户本人上传 3 天内可撤回；超级用户（root/admin）无时间限制。"""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.models import (
    BrmsSample,
    DcslimsSequencingRun,
    ImportLog,
    LabExperimentRecord,
    Project,
    User,
    ZblimsExtraction,
)
from app.services.admin_service import log_audit
from app.services.permission_service import can_revoke_any_import_log

REVOKE_WINDOW_DAYS = 3


def can_revoke_import(log: ImportLog, user: User) -> tuple[bool, str]:
    if log.revoked_at:
        return False, "该批次已撤回"
    if log.success_rows <= 0:
        return False, "该批次无成功导入记录"
    if can_revoke_any_import_log(user):
        return True, ""
    if not log.uploaded_by or log.uploaded_by != user.id:
        return False, "仅可撤回本人上传的批次"
    created = log.created_at or datetime.utcnow()
    if datetime.utcnow() - created > timedelta(days=REVOKE_WINDOW_DAYS):
        return False, f"超过 {REVOKE_WINDOW_DAYS} 天不可撤回，请联系系统管理员"
    return True, ""


async def revoke_import_log(db: AsyncSession, log_id: str, user: User) -> dict:
    r = await db.execute(
        select(ImportLog)
        .options(joinedload(ImportLog.project))
        .where(ImportLog.id == log_id)
    )
    log = r.scalar_one_or_none()
    if not log:
        raise HTTPException(404, "导入批次不存在")

    ok, reason = can_revoke_import(log, user)
    if not ok:
        raise HTTPException(403, reason)

    module = (log.module or "").upper()
    deleted = 0

    if module == "BRMS":
        dr = await db.execute(delete(BrmsSample).where(BrmsSample.import_log_id == log_id))
        deleted = dr.rowcount or 0
    elif module == "ZBLIMS":
        dr = await db.execute(delete(ZblimsExtraction).where(ZblimsExtraction.import_log_id == log_id))
        deleted = dr.rowcount or 0
    elif module == "DCSLIMS":
        dr = await db.execute(
            delete(DcslimsSequencingRun).where(DcslimsSequencingRun.import_log_id == log_id)
        )
        deleted = dr.rowcount or 0
    elif module == "LABEXP":
        dr = await db.execute(
            delete(LabExperimentRecord).where(LabExperimentRecord.import_log_id == log_id)
        )
        deleted = dr.rowcount or 0
    else:
        raise HTTPException(400, f"不支持的模块: {log.module}")

    log.revoked_at = datetime.utcnow()
    log.revoked_by = user.id
    detail = log.error_details if isinstance(log.error_details, dict) else {}
    detail = {**detail, "revoked": {"deleted_rows": deleted, "revoked_by": user.username}}
    log.error_details = detail

    await log_audit(
        db,
        user.id,
        "import_revoke",
        target_type="import_log",
        target_id=log.id,
        detail={
            "module": module,
            "file_name": log.file_name,
            "success_rows": log.success_rows,
            "deleted_rows": deleted,
            "project_id": log.project_id,
            "uploaded_by": log.uploaded_by,
        },
    )
    await db.flush()

    return {
        "import_log_id": log.id,
        "module": module,
        "deleted_rows": deleted,
        "revoked_at": log.revoked_at.isoformat(timespec="seconds"),
    }


async def list_import_logs(
    db: AsyncSession,
    user: User,
    *,
    module: str | None = None,
    limit: int = 30,
) -> list[dict]:
    stmt = (
        select(ImportLog, Project.name, User.username, User.full_name)
        .outerjoin(Project, Project.id == ImportLog.project_id)
        .outerjoin(User, User.id == ImportLog.uploaded_by)
        .order_by(ImportLog.created_at.desc())
        .limit(limit)
    )
    if module:
        mod = module.upper()
        stmt = stmt.where(ImportLog.module.in_([mod, mod.title(), module]))
    if not can_revoke_any_import_log(user):
        stmt = stmt.where(ImportLog.uploaded_by == user.id)

    r = await db.execute(stmt)
    super_user = can_revoke_any_import_log(user)
    out: list[dict] = []
    for log, project_name, username, full_name in r.all():
        can, reason = can_revoke_import(log, user)
        out.append(
            {
                "id": log.id,
                "module": log.module,
                "file_name": log.file_name,
                "project_id": log.project_id,
                "project_name": project_name,
                "total_rows": log.total_rows,
                "success_rows": log.success_rows,
                "failed_rows": log.failed_rows,
                "created_at": log.created_at.isoformat(timespec="seconds") if log.created_at else None,
                "revoked_at": log.revoked_at.isoformat(timespec="seconds") if log.revoked_at else None,
                "uploaded_by": log.uploaded_by,
                "uploaded_by_name": (full_name or username) if (full_name or username) else "—",
                "can_revoke": can,
                "revoke_hint": reason if not can else "",
                "manage_all_imports": super_user,
            }
        )
    return out
