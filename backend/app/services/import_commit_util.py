"""大导入分批提交：已成功行持久化，失败行仅记日志。"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import ImportLog


def commit_chunk_size() -> int:
    n = getattr(settings, "import_commit_chunk_size", 200) or 200
    return max(1, min(int(n), 2000))


async def flush_import_progress(
    db: AsyncSession,
    log: ImportLog,
    *,
    success: int,
    failed: int,
    errors: list[dict[str, Any]],
    skipped_identical: int = 0,
    skipped_conflict: int = 0,
) -> None:
    log.success_rows = success
    log.failed_rows = failed
    existing = log.error_details if isinstance(log.error_details, dict) else {}
    details: dict[str, Any] = {}
    if existing.get("columns"):
        details["columns"] = existing["columns"]
    if errors:
        details["errors"] = errors[-500:]
    if skipped_identical or skipped_conflict:
        details["skipped_identical"] = skipped_identical
        details["skipped_conflict"] = skipped_conflict
    log.error_details = details or None
    await db.flush()


async def commit_chunk(
    db: AsyncSession,
    log: ImportLog,
    *,
    success: int,
    failed: int,
    errors: list[dict[str, Any]],
    skipped_identical: int = 0,
    skipped_conflict: int = 0,
) -> ImportLog:
    """提交当前事务中已成功写入的行，并刷新 import_log 统计。"""
    await flush_import_progress(
        db,
        log,
        success=success,
        failed=failed,
        errors=errors,
        skipped_identical=skipped_identical,
        skipped_conflict=skipped_conflict,
    )
    await db.commit()
    merged = await db.merge(log)
    return merged
