"""业务记录变更日志（样本枢纽展示）。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.models import RecordChangeLog, User


async def log_record_change(
    db: AsyncSession,
    *,
    module: str,
    record_id: str,
    sample_name: str | None,
    user_id: str | None,
    action: str,
    summary: str,
    detail: dict[str, Any] | None = None,
) -> RecordChangeLog:
    row = RecordChangeLog(
        module=module.upper(),
        record_id=record_id,
        sample_name=(sample_name or "").strip() or None,
        user_id=user_id,
        action=action,
        summary=summary,
        detail=detail,
    )
    db.add(row)
    await db.flush()
    return row


async def list_sample_change_logs(
    db: AsyncSession,
    sample_name: str,
    brms_id: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    name = sample_name.strip()
    conds = [RecordChangeLog.sample_name == name]
    if brms_id:
        conds.append(RecordChangeLog.record_id == brms_id)
    stmt = (
        select(RecordChangeLog)
        .options(joinedload(RecordChangeLog.user))
        .where(or_(*conds))
        .order_by(RecordChangeLog.created_at.desc())
        .limit(limit)
    )
    r = await db.execute(stmt)
    out: list[dict[str, Any]] = []
    for log in r.scalars().all():
        u = log.user
        out.append(
            {
                "id": log.id,
                "module": log.module,
                "record_id": log.record_id,
                "sample_name": log.sample_name,
                "action": log.action,
                "summary": log.summary,
                "detail": log.detail,
                "user_id": log.user_id,
                "user_name": (u.full_name or u.username) if u else "系统",
                "username": u.username if u else None,
                "created_at": log.created_at.isoformat(timespec="seconds") if log.created_at else None,
            }
        )
    return out
