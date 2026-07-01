"""从 /data/LIMS 示例 Excel 初始化三模块数据（顺序：BRMS → ZBLIMS → DCSLIMS）。"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bootstrap import ensure_default_users
from app.bootstrap_projects import ensure_default_project
from app.config import settings
from app.models import BrmsSample, DcslimsSequencingRun, ZblimsExtraction
from app.services.module_services import BrmsService, DcslimsService, ZblimsService

DATA_DIR = Path(settings.lims_data_dir)


async def needs_seed(db: AsyncSession) -> bool:
    r = await db.execute(select(func.count()).select_from(BrmsSample))
    return (r.scalar() or 0) == 0


async def seed_from_excel_files(db: AsyncSession, data_dir: Path | None = None) -> dict:
    root = data_dir or DATA_DIR
    await ensure_default_users(db)
    project = await ensure_default_project(db)
    await db.commit()

    brms_svc = BrmsService()
    zblims_svc = ZblimsService()
    dcs_svc = DcslimsService()
    summary = {"imports": []}

    # 从下游表预收集样本名，保证 BRMS 可关联
    extra_names: set[str] = set()
    for path in root.glob("*提取质检*.xlsx"):
        for row in zblims_svc.parse_file(path).rows:
            n = row.get("客户样本名称")
            if n:
                extra_names.add(str(n).strip())
    for path in root.glob("测序数据*.xlsx"):
        for row in dcs_svc.parse_file(path).rows:
            n = row.get("样品名称")
            if n and row.get("状态") not in ("终止",):
                extra_names.add(str(n).strip())
    for name in sorted(extra_names):
        existing = await brms_svc.find_by_name(db, name)
        if not existing:
            db.add(
                BrmsSample(
                    sample_name=name,
                    sample_kind="raw",
                    status="registered",
                    source_file="seed-from-downstream",
                    project_id=project.id,
                )
            )
    await db.flush()

    for path in sorted(root.glob("华大送样表格*.xlsx")):
        log = await brms_svc.commit_file(db, path, None, ignore_errors=True, project_id=project.id)
        summary["imports"].append(
            {"module": "BRMS", "file": path.name, "ok": log.success_rows, "fail": log.failed_rows}
        )

    for path in sorted(root.glob("*提取质检*.xlsx")):
        log = await zblims_svc.commit_file(db, path, None, ignore_errors=True, project_id=project.id)
        summary["imports"].append(
            {"module": "ZBLIMS", "file": path.name, "ok": log.success_rows, "fail": log.failed_rows}
        )

    for path in sorted(root.glob("测序数据*.xlsx")):
        log = await dcs_svc.commit_file(db, path, None, ignore_errors=True, project_id=project.id)
        summary["imports"].append(
            {"module": "DCSLIMS", "file": path.name, "ok": log.success_rows, "fail": log.failed_rows}
        )

    summary["counts"] = {
        "brms_samples": (await db.execute(select(func.count()).select_from(BrmsSample))).scalar(),
        "zblims_extractions": (
            await db.execute(select(func.count()).select_from(ZblimsExtraction))
        ).scalar(),
        "dcslims_runs": (
            await db.execute(select(func.count()).select_from(DcslimsSequencingRun))
        ).scalar(),
    }
    return summary
