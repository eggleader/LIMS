"""混样池 Excel 导入。"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.importers.excel_utils import load_sheet_rows
from app.models import BrmsSample, MixedSampleMember, Project
from app.services.module_services import BrmsService


def parse_mixed_pool_rows(path) -> list[dict[str, Any]]:
    _, headers, rows = load_sheet_rows(path, header_row=1)
    return rows


def _cell(row: dict, *keys: str) -> str | None:
    for k in keys:
        v = row.get(k)
        if v is not None and str(v).strip() not in ("", "—", "-"):
            return str(v).strip()
    return None


async def preview_mixed_pools(db: AsyncSession, rows: list[dict]) -> dict:
    brms_r = await db.execute(select(BrmsSample))
    brms_by_name = {s.sample_name: s for s in brms_r.scalars().all()}
    proj_r = await db.execute(select(Project))
    proj_by_name = {p.name: p for p in proj_r.scalars().all()}

    out: list[dict] = []
    for i, row in enumerate(rows, start=2):
        pool_name = _cell(row, "混样池客户样本名称", "混样池ID", "客户样本名称")
        project_name = _cell(row, "归属项目", "项目")
        members_raw = _cell(row, "组成样本名称", "组成样本", "成员样本名称") or ""
        notes = _cell(row, "备注")
        errors: list[str] = []
        if not pool_name:
            errors.append("混样池客户样本名称为空")
        if pool_name and pool_name in brms_by_name and not brms_by_name[pool_name].is_mixed_pool:
            errors.append(f"「{pool_name}」已存在且非混样池记录")
        if not project_name:
            errors.append("归属项目为空")
        elif project_name not in proj_by_name:
            errors.append(f"项目「{project_name}」不存在")
        members = [m.strip() for m in members_raw.replace("，", ";").replace(",", ";").split(";") if m.strip()]
        if not members:
            errors.append("组成样本名称为空")
        missing = [m for m in members if m not in brms_by_name]
        if missing:
            errors.append(f"组成样本不在 BRMS：{', '.join(missing[:5])}")
        out.append(
            {
                "_row_id": str(uuid.uuid4()),
                "_selected": len(errors) == 0,
                "_errors": errors,
                "混样池客户样本名称": pool_name,
                "归属项目": project_name,
                "组成样本名称": ";".join(members),
                "备注": notes,
                "_members": members,
                "_project_id": proj_by_name[project_name].id if project_name in proj_by_name else None,
            }
        )
    return {
        "module": "MIXED",
        "columns": ["混样池客户样本名称", "归属项目", "组成样本名称", "备注"],
        "rows": out,
        "total_rows": len(out),
        "valid_rows": sum(1 for r in out if not r.get("_errors")),
    }


async def commit_mixed_pools(db: AsyncSession, rows: list[dict], uploaded_by: str | None = None) -> dict:
    brms_svc = BrmsService()
    ok = fail = 0
    for row in rows:
        if not row.get("_selected"):
            fail += 1
            continue
        if row.get("_errors"):
            fail += 1
            continue
        pool_name = row.get("混样池客户样本名称")
        project_id = row.get("_project_id")
        members = row.get("_members") or []
        existing = await brms_svc.find_by_name(db, str(pool_name))
        if existing:
            pool = existing
            pool.is_mixed_pool = True
            pool.exclude_from_stats = True
            pool.project_id = project_id
            pool.notes = row.get("备注") or pool.notes
        else:
            pool = BrmsSample(
                id=str(uuid.uuid4()),
                sample_name=str(pool_name),
                sample_kind="raw",
                is_mixed_pool=True,
                exclude_from_stats=True,
                project_id=project_id,
                notes=row.get("备注"),
                status="registered",
                source_file="mixed_pool_import",
            )
            db.add(pool)
            await db.flush()

        await db.execute(delete(MixedSampleMember).where(MixedSampleMember.pool_brms_id == pool.id))
        for mname in members:
            member = await brms_svc.find_by_name(db, mname)
            if not member:
                fail += 1
                continue
            db.add(
                MixedSampleMember(
                    id=str(uuid.uuid4()),
                    pool_brms_id=pool.id,
                    member_brms_id=member.id,
                )
            )
        ok += 1
    await db.flush()
    return {"success_rows": ok, "failed_rows": fail, "total_rows": len(rows)}
