from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.importers.base import ParseResult
from app.importers.registry import detect_import_type, get_parser
from app.models import Extraction, ImportLog, Library, Project, Sample, SequencingRun
from app.schemas.import_schemas import ImportValidateResponse, RowValidationError


def _map_row(row: dict[str, Any], column_mapping: dict[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for file_col, sys_field in column_mapping.items():
        if file_col in row:
            out[sys_field] = row[file_col]
    return out


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class ImportService:
    def __init__(self, db: AsyncSession):
        self.db = db

    def parse_file(
        self, path: Path, import_type: str | None = None
    ) -> ParseResult:
        detected = import_type or detect_import_type(path)
        return get_parser(detected).parse(path)

    async def get_or_create_project(
        self,
        project_id: str | None,
        project_code: str | None,
        project_name: str | None,
    ) -> Project:
        if project_id:
            proj = await self.db.get(Project, project_id)
            if proj:
                return proj
        if project_code:
            r = await self.db.execute(
                select(Project).where(Project.code == project_code)
            )
            proj = r.scalar_one_or_none()
            if proj:
                return proj
        name = project_name or project_code or "默认项目"
        proj = Project(code=project_code, name=name)
        self.db.add(proj)
        await self.db.flush()
        return proj

    async def find_sample(
        self, project_id: str, sample_code: str | None, sample_name: str | None
    ) -> Sample | None:
        if sample_code:
            r = await self.db.execute(
                select(Sample).where(
                    Sample.project_id == project_id,
                    Sample.sample_code == str(sample_code).strip(),
                )
            )
            s = r.scalar_one_or_none()
            if s:
                return s
        if sample_name:
            r = await self.db.execute(
                select(Sample).where(
                    Sample.project_id == project_id,
                    Sample.sample_name == str(sample_name).strip(),
                )
            )
            return r.scalar_one_or_none()
        return None

    def validate_rows(
        self,
        result: ParseResult,
        project_id: str | None = None,
        existing_sample_codes: set[str] | None = None,
        existing_sample_names: set[str] | None = None,
    ) -> ImportValidateResponse:
        errors: list[RowValidationError] = []
        valid_preview: list[dict[str, Any]] = []
        valid_count = 0
        mapping = result.column_mapping

        for idx, row in enumerate(result.rows, start=1):
            mapped = _map_row(row, mapping)
            row_errors: list[RowValidationError] = []

            if result.import_type == "sample":
                if not mapped.get("sample_name"):
                    row_errors.append(
                        RowValidationError(
                            row_index=idx, field="sample_name", message="缺少客户样本名称"
                        )
                    )
            elif result.import_type == "nucleic":
                if not mapped.get("sample_name"):
                    row_errors.append(
                        RowValidationError(
                            row_index=idx, field="sample_name", message="缺少客户样本名称"
                        )
                    )
            elif result.import_type == "extraction":
                code = mapped.get("sample_code")
                name = mapped.get("sample_name")
                if not code and not name:
                    row_errors.append(
                        RowValidationError(
                            row_index=idx,
                            field="sample_code",
                            message="缺少样本编号或客户样本名称",
                        )
                    )
                elif project_id and existing_sample_codes is not None:
                    linked = (code and str(code) in existing_sample_codes) or (
                        name and str(name) in existing_sample_names
                    )
                    if not linked:
                        row_errors.append(
                            RowValidationError(
                                row_index=idx,
                                message=f"关联失败：样本不存在 ({code or name})",
                                link_error=True,
                            )
                        )
            elif result.import_type == "sequencing":
                status = row.get("状态") or mapped.get("delivery_status")
                data_file = row.get("数据文件名称") or mapped.get("data_file_name")
                if status in settings.sequencing_skip_statuses:
                    continue
                if not mapped.get("sample_name"):
                    row_errors.append(
                        RowValidationError(
                            row_index=idx, field="sample_name", message="缺少样品名称"
                        )
                    )
                elif project_id and existing_sample_names is not None:
                    if str(mapped["sample_name"]) not in existing_sample_names:
                        row_errors.append(
                            RowValidationError(
                                row_index=idx,
                                message=f"关联失败：样本不存在 ({mapped['sample_name']})",
                                link_error=True,
                            )
                        )
                if not data_file:
                    row_errors.append(
                        RowValidationError(
                            row_index=idx,
                            field="data_file_name",
                            message="缺少数据文件名称",
                        )
                    )

            if row_errors:
                errors.extend(row_errors)
            else:
                valid_count += 1
                if len(valid_preview) < 10:
                    valid_preview.append(mapped)

        total = len(result.rows)
        return ImportValidateResponse(
            import_type=result.import_type,
            total_rows=total,
            valid_rows=valid_count,
            invalid_rows=total - valid_count,
            errors=errors,
            preview_valid=valid_preview,
        )

    async def commit(
        self,
        path: Path,
        result: ParseResult,
        project_id: str | None,
        project_code: str | None,
        project_name: str | None,
        ignore_errors: bool = False,
        uploaded_by: str | None = None,
    ) -> ImportLog:
        proj = await self.get_or_create_project(project_id, project_code, project_name)
        pid = proj.id

        r = await self.db.execute(select(Sample).where(Sample.project_id == pid))
        samples = list(r.scalars().all())
        codes = {s.sample_code for s in samples if s.sample_code}
        names = {s.sample_name for s in samples}

        validation = self.validate_rows(
            result, project_id=pid, existing_sample_codes=codes, existing_sample_names=names
        )
        error_by_row: dict[int, list[RowValidationError]] = {}
        for e in validation.errors:
            error_by_row.setdefault(e.row_index, []).append(e)

        success = 0
        failed = 0
        commit_errors: list[dict[str, Any]] = []

        for idx, row in enumerate(result.rows, start=1):
            if idx in error_by_row:
                if not ignore_errors:
                    failed += 1
                    commit_errors.append(
                        {"row_index": idx, "errors": [e.model_dump() for e in error_by_row[idx]]}
                    )
                    continue
                if any(e.link_error for e in error_by_row[idx]):
                    failed += 1
                    continue

            mapped = _map_row(row, result.column_mapping)
            try:
                if result.import_type in ("sample", "nucleic"):
                    await self._upsert_sample(pid, mapped, result.import_type)
                elif result.import_type == "extraction":
                    await self._insert_extraction(pid, mapped, row)
                elif result.import_type == "sequencing":
                    status = row.get("状态")
                    if status in settings.sequencing_skip_statuses:
                        continue
                    await self._insert_sequencing(pid, mapped, row)
                success += 1
            except Exception as exc:  # noqa: BLE001
                failed += 1
                commit_errors.append({"row_index": idx, "message": str(exc)})

        log = ImportLog(
            import_type=result.import_type,
            file_name=path.name,
            project_id=pid,
            uploaded_by=uploaded_by,
            total_rows=len(result.rows),
            success_rows=success,
            failed_rows=failed,
            error_details={"errors": commit_errors} if commit_errors else None,
        )
        self.db.add(log)
        await self.db.commit()
        await self.db.refresh(log)
        return log

    async def _upsert_sample(
        self, project_id: str, mapped: dict[str, Any], import_type: str
    ) -> Sample:
        name = str(mapped["sample_name"]).strip()
        sample = await self.find_sample(project_id, mapped.get("sample_code"), name)
        status = "library_prepared" if import_type == "nucleic" else "registered"
        host = mapped.get("host_species") or mapped.get("species")
        tissue = mapped.get("tissue_type") or mapped.get("sample_type")
        if sample:
            if host:
                sample.host_species = str(host)
            if tissue:
                sample.tissue_type = str(tissue)
            if mapped.get("volume"):
                sample.volume = str(mapped["volume"])
            if mapped.get("region"):
                sample.region = str(mapped["region"])
            if mapped.get("habitat"):
                sample.habitat = str(mapped["habitat"])
            if mapped.get("notes"):
                sample.notes = str(mapped["notes"])
            sample.status = status
        else:
            sample = Sample(
                project_id=project_id,
                sample_name=name,
                sample_code=str(mapped["sample_code"]).strip() if mapped.get("sample_code") else None,
                host_species=str(host) if host else None,
                tissue_type=str(tissue) if tissue else None,
                volume=str(mapped["volume"]) if mapped.get("volume") else None,
                region=str(mapped["region"]) if mapped.get("region") else None,
                habitat=str(mapped["habitat"]) if mapped.get("habitat") else None,
                notes=str(mapped["notes"]) if mapped.get("notes") else None,
                status=status,
            )
            self.db.add(sample)
        await self.db.flush()
        return sample

    async def _get_or_create_library(
        self, project_id: str, library_code: str | None, mapped: dict[str, Any]
    ) -> Library | None:
        if not library_code:
            return None
        code = str(library_code).strip()
        r = await self.db.execute(
            select(Library).where(
                Library.project_id == project_id,
                Library.library_code == code,
            )
        )
        lib = r.scalar_one_or_none()
        if lib:
            return lib
        lib = Library(
            project_id=project_id,
            library_code=code,
            protocol=mapped.get("library_type"),
            index_sequence=str(mapped.get("barcode")) if mapped.get("barcode") else None,
        )
        self.db.add(lib)
        await self.db.flush()
        return lib

    async def _insert_extraction(
        self, project_id: str, mapped: dict[str, Any], raw: dict[str, Any]
    ) -> Extraction:
        sample = await self.find_sample(
            project_id, mapped.get("sample_code"), mapped.get("sample_name")
        )
        if not sample:
            raise ValueError("样本不存在，无法创建提取记录")
        if mapped.get("sample_code") and not sample.sample_code:
            sample.sample_code = str(mapped["sample_code"]).strip()
        sample.status = "extracted"
        ext = Extraction(
            sample_id=sample.id,
            derivative_code=mapped.get("derivative_code"),
            concentration=_to_float(mapped.get("concentration") or mapped.get("concentration_ng_ul")),
            volume=_to_float(mapped.get("volume") or mapped.get("volume_ul")),
            rin=_to_float(mapped.get("rin")),
            result_note=mapped.get("result_note"),
            raw=raw,
        )
        self.db.add(ext)
        await self.db.flush()
        return ext

    async def _insert_sequencing(
        self, project_id: str, mapped: dict[str, Any], raw: dict[str, Any]
    ) -> SequencingRun:
        sample = await self.find_sample(project_id, None, mapped.get("sample_name"))
        lib = await self._get_or_create_library(
            project_id, mapped.get("library_code"), mapped
        )
        base_gb = _to_float(raw.get("BaseNum") or mapped.get("base_num"))
        run = SequencingRun(
            library_id=lib.id if lib else None,
            sample_id=sample.id if sample else None,
            production_sample_id=mapped.get("production_sample_id"),
            sample_name=mapped.get("sample_name"),
            platform=mapped.get("platform"),
            strategy=mapped.get("seq_type"),
            raw_data_gb=base_gb,
            q30_percent=_to_float(mapped.get("q30_total")),
            data_file_name=mapped.get("data_file_name"),
            task_order_no=mapped.get("task_order_no"),
            delivery_status=mapped.get("delivery_status"),
            raw=raw,
        )
        if sample:
            sample.status = "sequenced"
        self.db.add(run)
        await self.db.flush()
        return run


async def save_upload(upload_file) -> Path:
    suffix = Path(upload_file.filename or "upload.xlsx").suffix
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    content = await upload_file.read()
    tmp.write(content)
    tmp.close()
    return Path(tmp.name)
