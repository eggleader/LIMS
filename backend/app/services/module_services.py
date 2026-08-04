from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.importers.brms_bgi import BrmsBgiImporter
from app.services.submitted_at_util import normalize_collection_date, resolve_dcs_submitted_at
from app.importers.extraction_qc import ExtractionQcImporter
from app.importers.registry import get_parser
from app.importers.sequencing_bgi import BgiSequencingImporter
from app.models import BrmsSample, DcslimsSequencingRun, ImportLog, ZblimsExtraction


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _coerce_optional_str(v: Any) -> str | None:
    """Excel 数字单元格写入文本列（如备注=1）时转为字符串。"""
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip()
        return s if s else None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        s = str(v).strip()
        return s if s else None
    s = str(v).strip()
    return s if s else None


def _map_row(row: dict[str, Any], mapping: dict[str, str]) -> dict[str, Any]:
    return {sys_f: row[fc] for fc, sys_f in mapping.items() if fc in row}


def make_dcslims_run_uid(row: dict[str, Any]) -> str:
    """每行测序/加测记录唯一键。同一生产样品编号可有多行（加测、不同数据文件等）。"""
    parts = [
        row.get("生产样品编号"),
        row.get("样品名称"),
        row.get("任务单号"),
        row.get("数据文件名称"),
        row.get("文库号"),
        row.get("Barcode号"),
        row.get("子文库号"),
        row.get("加测样品编号 ") or row.get("加测样品编号"),
        row.get("加测状态"),
        row.get("状态"),
        row.get("交付时间"),
        row.get("上机时间"),
        row.get("下机时间"),
    ]
    key = "|".join(str(p).strip() for p in parts if p is not None and str(p).strip())
    return f"DCS:{key or 'unknown'}"


def extract_batch_no(filename: str) -> str | None:
    m = re.search(r"(SPRT\d+)", filename)
    return m.group(1) if m else None


class BrmsService:
    def parse_file(self, path: Path):
        return BrmsBgiImporter().parse(path)

    async def find_by_name(self, db: AsyncSession, sample_name: str) -> BrmsSample | None:
        r = await db.execute(
            select(BrmsSample).where(BrmsSample.sample_name == str(sample_name).strip())
        )
        return r.scalar_one_or_none()

    async def upsert_from_row(
        self,
        db: AsyncSession,
        mapped: dict[str, Any],
        kind: str,
        raw: dict,
        source_file: str,
        *,
        project_id: str | None = None,
        import_log_id: str | None = None,
        entered_at: datetime | None = None,
        submitted_at: datetime | None = None,
        existing: BrmsSample | None = None,
    ) -> BrmsSample:
        name = str(mapped["sample_name"]).strip()
        if existing is None:
            existing = await self.find_by_name(db, name)
        fields = {
            "sample_kind": kind,
            "sample_code": mapped.get("sample_code"),
            "host_species": mapped.get("host_species"),
            "tissue_type": mapped.get("tissue_type"),
            "collection_date": (
                normalize_collection_date(mapped["collection_date"])
                if mapped.get("collection_date")
                else None
            ),
            "volume": _coerce_optional_str(mapped.get("volume")),
            "container_type": _coerce_optional_str(mapped.get("container_type")),
            "container_spec": _coerce_optional_str(mapped.get("container_spec")),
            "preservative": _coerce_optional_str(mapped.get("preservative")),
            "seq_type_planned": _coerce_optional_str(mapped.get("seq_type_planned")),
            "storage_condition": _coerce_optional_str(mapped.get("storage_condition")),
            "concentration": _to_float(mapped.get("concentration")),
            "a280_a260": _to_float(mapped.get("a280_a260")),
            "a260_a230": _to_float(mapped.get("a260_a230")),
            "rin": _to_float(mapped.get("rin")),
            "region": _coerce_optional_str(mapped.get("region")),
            "habitat": _coerce_optional_str(mapped.get("habitat")),
            "notes": _coerce_optional_str(mapped.get("notes")),
            "source_file": source_file,
            "raw": raw,
            "status": "nucleic_registered" if kind == "nucleic" else "registered",
            "project_id": project_id,
            "import_log_id": import_log_id,
            "submitted_at": submitted_at or entered_at or datetime.now(timezone.utc).replace(tzinfo=None),
            "entered_at": entered_at or datetime.now(timezone.utc).replace(tzinfo=None),
        }
        if existing:
            for k, v in fields.items():
                if v is not None:
                    setattr(existing, k, v)
            return existing
        sample = BrmsSample(sample_name=name, **fields)
        db.add(sample)
        await db.flush()
        return sample

    async def commit_file(
        self,
        db: AsyncSession,
        path: Path,
        uploaded_by: str | None,
        ignore_errors: bool = False,
        project_id: str | None = None,
    ) -> ImportLog:
        result = self.parse_file(path)
        kind = result.meta.get("sample_kind", "raw")
        entered_at = datetime.now(timezone.utc).replace(tzinfo=None)
        log = ImportLog(
            module="BRMS",
            import_type=kind,
            file_name=path.name,
            uploaded_by=uploaded_by,
            project_id=project_id,
            total_rows=len(result.rows),
            success_rows=0,
            failed_rows=0,
        )
        db.add(log)
        await db.flush()
        success, failed, errors = 0, 0, []
        for idx, row in enumerate(result.rows, start=1):
            mapped = _map_row(row, result.column_mapping)
            if not mapped.get("sample_name"):
                failed += 1
                errors.append({"row": idx, "message": "缺少客户样本名称"})
                continue
            try:
                await self.upsert_from_row(
                    db,
                    mapped,
                    kind,
                    row,
                    path.name,
                    project_id=project_id,
                    import_log_id=log.id,
                    entered_at=entered_at,
                )
                success += 1
            except Exception as exc:  # noqa: BLE001
                failed += 1
                errors.append({"row": idx, "message": str(exc)})
                if not ignore_errors:
                    raise
        log.success_rows = success
        log.failed_rows = failed
        log.error_details = {"errors": errors} if errors else None
        await db.commit()
        await db.refresh(log)
        return log


class ZblimsService:
    def parse_file(self, path: Path):
        return ExtractionQcImporter().parse(path)

    async def commit_file(
        self,
        db: AsyncSession,
        path: Path,
        uploaded_by: str | None,
        ignore_errors: bool = False,
        project_id: str | None = None,
    ) -> ImportLog:
        result = self.parse_file(path)
        batch_no = extract_batch_no(path.name)
        brms = BrmsService()
        entered_at = datetime.now(timezone.utc).replace(tzinfo=None)
        log = ImportLog(
            module="ZBLIMS",
            import_type="extraction",
            file_name=path.name,
            uploaded_by=uploaded_by,
            project_id=project_id,
            total_rows=len(result.rows),
            success_rows=0,
            failed_rows=0,
        )
        db.add(log)
        await db.flush()
        success, failed, errors = 0, 0, []
        for idx, row in enumerate(result.rows, start=1):
            cust_name = row.get("客户样本名称")
            deriv = row.get("衍生物编号")
            if not cust_name or not deriv:
                failed += 1
                errors.append({"row": idx, "message": "缺少客户样本名称或衍生物编号"})
                continue
            sample = await brms.find_by_name(db, str(cust_name).strip())
            link_status = "linked" if sample else "pending"
            if not sample and not ignore_errors:
                failed += 1
                errors.append(
                    {"row": idx, "message": f"BRMS 中无样本: {cust_name}", "link_error": True}
                )
                continue
            deriv_s = str(deriv).strip()
            cust_s = str(cust_name).strip()
            r = await db.execute(
                select(ZblimsExtraction).where(
                    ZblimsExtraction.derivative_code == deriv_s,
                    ZblimsExtraction.customer_sample_name == cust_s,
                )
            )
            if r.scalar_one_or_none():
                failed += 1
                errors.append(
                    {"row": idx, "message": f"相同客户样本与衍生物编号已存在: {cust_s} / {deriv_s}"}
                )
                continue
            ext = ZblimsExtraction(
                brms_sample_id=sample.id if sample else None,
                customer_sample_name=str(cust_name).strip(),
                sample_code=str(row["样本编号"]).strip() if row.get("样本编号") else None,
                derivative_code=str(deriv).strip(),
                batch_no=batch_no,
                concentration=_to_float(row.get("浓度(ng/μL)")),
                volume=_to_float(row.get("体积(μL)")),
                total_ug=_to_float(row.get("总量(μg)")),
                rin=_to_float(row.get("RIN/RQN")),
                ratio_28s_18s=_to_float(row.get("28S/18S")),
                elution_buffer=row.get("核酸洗脱液"),
                result_note=row.get("结果说明"),
                link_status=link_status,
                project_id=project_id,
                import_log_id=log.id,
                entered_at=entered_at,
                raw=row,
            )
            db.add(ext)
            if sample:
                sample.status = "extracted"
            success += 1
        await db.flush()
        log.success_rows = success
        log.failed_rows = failed
        log.error_details = {"errors": errors} if errors else None
        await db.commit()
        await db.refresh(log)
        return log


class DcslimsService:
    def parse_file(self, path: Path):
        return BgiSequencingImporter().parse(path)

    async def _next_run_index(self, db: AsyncSession, brms_sample_id: str | None, sample_name: str) -> int:
        if brms_sample_id:
            r = await db.execute(
                select(func.count()).where(DcslimsSequencingRun.brms_sample_id == brms_sample_id)
            )
        else:
            r = await db.execute(
                select(func.count()).where(DcslimsSequencingRun.sample_name == sample_name)
            )
        return (r.scalar() or 0) + 1

    async def commit_file(
        self,
        db: AsyncSession,
        path: Path,
        uploaded_by: str | None,
        ignore_errors: bool = False,
        project_id: str | None = None,
    ) -> ImportLog:
        result = self.parse_file(path)
        brms = BrmsService()
        entered_at = datetime.now(timezone.utc).replace(tzinfo=None)
        log = ImportLog(
            module="DCSLIMS",
            import_type="sequencing",
            file_name=path.name,
            uploaded_by=uploaded_by,
            project_id=project_id,
            total_rows=len(result.rows),
            success_rows=0,
            failed_rows=0,
        )
        db.add(log)
        await db.flush()
        success, failed, errors = 0, 0, []
        for idx, row in enumerate(result.rows, start=1):
            status = row.get("状态")
            if status in settings.sequencing_skip_statuses:
                continue
            sample_name = row.get("样品名称")
            retest_id = row.get("加测样品编号 ") or row.get("加测样品编号")
            retest_st = row.get("加测状态")
            retest_id_s = str(retest_id).strip() if retest_id else None
            retest_st_s = str(retest_st).strip() if retest_st else None
            is_retest = bool(
                retest_id_s or (retest_st_s and retest_st_s not in ("不需加测",))
            )
            if not sample_name:
                failed += 1
                errors.append({"row": idx, "message": "缺少样品名称"})
                continue
            name = str(sample_name).strip()
            run_uid = make_dcslims_run_uid(row)
            r = await db.execute(
                select(DcslimsSequencingRun).where(DcslimsSequencingRun.run_uid == run_uid)
            )
            if r.scalar_one_or_none():
                failed += 1
                errors.append({"row": idx, "message": f"测序记录已存在: {run_uid}"})
                continue
            sample = await brms.find_by_name(db, name)
            link_status = "linked" if sample else "pending"
            if not sample and not ignore_errors:
                failed += 1
                errors.append({"row": idx, "message": f"BRMS 中无样本: {name}", "link_error": True})
                continue
            run_index = await self._next_run_index(db, sample.id if sample else None, name)
            row_submitted, _ = resolve_dcs_submitted_at(row, entered_at)
            run = DcslimsSequencingRun(
                run_uid=run_uid,
                brms_sample_id=sample.id if sample else None,
                sample_name=name,
                run_index=run_index,
                is_retest=is_retest,
                retest_sample_id=retest_id_s,
                retest_status=retest_st_s,
                production_sample_id=row.get("生产样品编号"),
                data_file_name=row.get("数据文件名称"),
                library_code=row.get("文库号"),
                barcode=str(row.get("Barcode号")) if row.get("Barcode号") is not None else None,
                task_order_no=row.get("任务单号"),
                delivery_status=status,
                project_code=row.get("项目编号"),
                project_name=row.get("项目名称"),
                platform=str(row.get("测序平台")).strip()
                if row.get("测序平台") is not None
                else None,
                seq_type=row.get("测序类型"),
                q30_percent=_to_float(row.get(">Q30%(total)")),
                raw_data_gb=_to_float(row.get("BaseNum")),
                link_status=link_status,
                project_id=project_id,
                import_log_id=log.id,
                submitted_at=row_submitted,
                entered_at=entered_at,
                raw=row,
            )
            db.add(run)
            if sample:
                sample.status = "sequenced"
            success += 1
        await db.flush()
        log.success_rows = success
        log.failed_rows = failed
        log.error_details = {"errors": errors} if errors else None
        await db.commit()
        await db.refresh(log)
        return log
