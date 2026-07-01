"""实验管理记录解析与入库字段映射。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.importers.lab_experiment import LabExperimentImporter
from app.models import BrmsSample, LabExperimentRecord, Project


def row_to_lab_fields(row: dict[str, Any]) -> dict[str, Any]:
    def g(*keys: str):
        for k in keys:
            v = row.get(k)
            if v is not None and str(v).strip() not in ("", "—", "-"):
                return str(v).strip()
        return None

    return {
        "experiment_type": g("实验内容"),
        "lab_code": g("编号（日期+联排）"),
        "storage_location": g("位置"),
        "lab_sample_name": g("样本名"),
        "customer_sample_name": g("客户样本名") or "",
        "topic": g("课题"),
        "pool_type": g("混样/单样"),
        "sample_source": g("样本来源"),
        "sample_type": g("样品类型"),
        "library_date": _fmt_excel_date(row.get("建库日期")),
        "sequencing_mode": g("测序"),
        "task_order": g("单号"),
        "target_data_gb": g("目标数据量"),
        "notes": g("备注"),
        "project_name_text": g("项目"),
    }


def _fmt_excel_date(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, (int, float)) and v > 40000:
        from datetime import timedelta

        base = datetime(1899, 12, 30)
        return (base + timedelta(days=float(v))).strftime("%Y-%m-%d")
    s = str(v).strip()
    return s or None


class LabExperimentService:
    importer = LabExperimentImporter()

    async def validate_row(
        self,
        db: AsyncSession,
        row: dict[str, Any],
        brms_by_name: dict[str, BrmsSample],
        projects_by_name: dict[str, Project],
    ) -> tuple[dict[str, Any] | None, list[str]]:
        fields = row_to_lab_fields(row)
        errors: list[str] = []
        cname = fields.get("customer_sample_name") or ""
        if not cname:
            errors.append("客户样本名称为空")
            return None, errors

        brms = brms_by_name.get(cname)
        if not brms:
            errors.append(f"客户样本名称「{cname}」不在 BRMS 库内，已跳过")
            return None, errors

        pname = fields.get("project_name_text")
        project = projects_by_name.get(pname) if pname else None
        if pname and not project:
            errors.append(f"项目名称「{pname}」不存在")
            return None, errors
        if project and brms.project_id and brms.project_id != project.id:
            errors.append(f"样本归属项目与表格项目「{pname}」不一致")

        fields["brms_sample_id"] = brms.id
        fields["project_id"] = project.id if project else brms.project_id
        fields["raw"] = dict(row)
        return fields, errors

    async def prefetch_context(self, db: AsyncSession) -> tuple[dict[str, BrmsSample], dict[str, Project]]:
        brms_r = await db.execute(select(BrmsSample))
        brms_by_name = {s.sample_name: s for s in brms_r.scalars().all()}
        proj_r = await db.execute(select(Project))
        projects_by_name = {p.name: p for p in proj_r.scalars().all()}
        return brms_by_name, projects_by_name

    def record_from_fields(self, fields: dict[str, Any], **extra) -> LabExperimentRecord:
        data = {k: v for k, v in fields.items() if k not in ("project_name_text",)}
        data.update(extra)
        return LabExperimentRecord(**data)
