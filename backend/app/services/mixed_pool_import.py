"""混样池 Excel 导入（每行一个原始样本，同一混样池 ID 可占多行）。"""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.importers.excel_utils import load_sheet_rows
from app.models import BrmsSample, MixedSampleMember, Project
from app.services.module_services import BrmsService

COLUMNS = ["原始样本名称", "混样池客户样本名称", "归属项目", "备注"]

MIXED_POOL_HEADER_MARKERS = (
    "混样池客户样本名称",
    "混样池ID",
)
MIXED_MEMBER_HEADER_MARKERS = (
    "原始样本名称",
    "组成样本名称",
    "成员样本名称",
)


def _mixed_pool_sheet_name(path) -> str | None:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True)
    try:
        for name in wb.sheetnames:
            if "混样" in name and "说明" not in name:
                return name
        for name in wb.sheetnames:
            if "混样" in name:
                return name
        return wb.sheetnames[0] if wb.sheetnames else None
    finally:
        wb.close()


def detect_mixed_pool_workbook(path) -> bool:
    """混样登记模板：工作表或表头含混样池字段，而非华大「送样表格」。"""
    from pathlib import Path as P

    if "混样" in P(path).name:
        return True
    sheet = _mixed_pool_sheet_name(path)
    if sheet and "混样" in sheet:
        return True
    _, headers, _ = load_sheet_rows(path, sheet_name=sheet, header_row=1)
    header_set = {str(h).strip() for h in headers if h}
    has_pool = any(m in header_set for m in MIXED_POOL_HEADER_MARKERS)
    has_member = any(m in header_set for m in MIXED_MEMBER_HEADER_MARKERS)
    if has_pool and has_member:
        return True
    return False


def parse_mixed_pool_rows(path) -> list[dict[str, Any]]:
    sheet = _mixed_pool_sheet_name(path)
    _, headers, rows = load_sheet_rows(path, sheet_name=sheet, header_row=1)
    return rows


def _cell(row: dict, *keys: str) -> str | None:
    for k in keys:
        v = row.get(k)
        if v is not None and str(v).strip() not in ("", "—", "-"):
            return str(v).strip()
    return None


def _member_name(row: dict) -> str | None:
    return _cell(row, "原始样本名称", "组成样本名称", "成员样本名称", "客户样本名称")


async def preview_mixed_pools(db: AsyncSession, rows: list[dict]) -> dict:
    brms_r = await db.execute(select(BrmsSample))
    brms_by_name = {s.sample_name: s for s in brms_r.scalars().all()}
    proj_r = await db.execute(select(Project))
    proj_by_name = {p.name: p for p in proj_r.scalars().all()}

    out: list[dict] = []
    for row in rows:
        member_name = _member_name(row)
        pool_name = _cell(row, "混样池客户样本名称", "混样池ID")
        project_name = _cell(row, "归属项目", "项目")
        notes = _cell(row, "备注")
        errors: list[str] = []
        if not member_name:
            errors.append("原始样本名称为空")
        elif member_name not in brms_by_name:
            errors.append(f"原始样本「{member_name}」不在 BRMS")
        elif brms_by_name[member_name].is_mixed_pool:
            errors.append(f"「{member_name}」已是混样池 ID，不能作为组成样本")
        if not pool_name:
            errors.append("混样池客户样本名称为空")
        elif (
            pool_name in brms_by_name
            and not brms_by_name[pool_name].is_mixed_pool
            and brms_by_name[pool_name].sample_name != member_name
        ):
            errors.append(f"「{pool_name}」已存在且非混样池记录")
        if not project_name:
            errors.append("归属项目为空")
        elif project_name not in proj_by_name:
            errors.append(f"项目「{project_name}」不存在")
        out.append(
            {
                "_row_id": str(uuid.uuid4()),
                "_selected": len(errors) == 0,
                "_errors": errors,
                "原始样本名称": member_name,
                "混样池客户样本名称": pool_name,
                "归属项目": project_name,
                "备注": notes,
                "_member_name": member_name,
                "_project_id": proj_by_name[project_name].id if project_name in proj_by_name else None,
            }
        )
    return {
        "module": "MIXED",
        "columns": COLUMNS,
        "rows": out,
        "total_rows": len(out),
        "valid_rows": sum(1 for r in out if not r.get("_errors")),
    }


async def commit_mixed_pools(db: AsyncSession, rows: list[dict], uploaded_by: str | None = None) -> dict:
    brms_svc = BrmsService()
    pools: dict[str, list[dict]] = defaultdict(list)
    fail = 0

    for row in rows:
        if not row.get("_selected") or row.get("_errors"):
            fail += 1
            continue
        pool_name = row.get("混样池客户样本名称")
        if not pool_name:
            fail += 1
            continue
        pools[str(pool_name).strip()].append(row)

    ok = 0
    for pool_name, pool_rows in pools.items():
        project_ids = {r.get("_project_id") for r in pool_rows if r.get("_project_id")}
        if len(project_ids) > 1:
            fail += len(pool_rows)
            continue
        project_id = next(iter(project_ids)) if project_ids else None
        members = []
        for r in pool_rows:
            m = r.get("_member_name") or r.get("原始样本名称")
            if m and m not in members:
                members.append(str(m).strip())
        if not members:
            fail += len(pool_rows)
            continue

        notes = next((r.get("备注") for r in pool_rows if r.get("备注")), None)
        existing = await brms_svc.find_by_name(db, pool_name)
        if existing:
            pool = existing
            pool.is_mixed_pool = True
            pool.exclude_from_stats = True
            if project_id:
                pool.project_id = project_id
            if notes:
                pool.notes = notes
        else:
            pool = BrmsSample(
                id=str(uuid.uuid4()),
                sample_name=pool_name,
                sample_kind="raw",
                is_mixed_pool=True,
                exclude_from_stats=True,
                project_id=project_id,
                notes=notes,
                status="registered",
                source_file="mixed_pool_import",
            )
            db.add(pool)
            await db.flush()

        await db.execute(delete(MixedSampleMember).where(MixedSampleMember.pool_brms_id == pool.id))
        linked = 0
        for mname in members:
            member = await brms_svc.find_by_name(db, mname)
            if not member:
                continue
            db.add(
                MixedSampleMember(
                    id=str(uuid.uuid4()),
                    pool_brms_id=pool.id,
                    member_brms_id=member.id,
                )
            )
            linked += 1
        if linked:
            ok += 1
        else:
            fail += len(pool_rows)
    await db.flush()
    return {"success_rows": ok, "failed_rows": fail, "total_rows": len(rows)}
