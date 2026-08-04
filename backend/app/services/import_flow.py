"""导入预览、可编辑提交、手动录入。"""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.importers.brms_bgi import detect_brms_kind
from app.models import BrmsSample, DcslimsSequencingRun, ImportLog, LabExperimentRecord, ZblimsExtraction
from app.services.module_services import (
    BrmsService,
    DcslimsService,
    ZblimsService,
    _map_row,
    _to_float,
    extract_batch_no,
    make_dcslims_run_uid,
)
from app.services.project_service import resolve_project
from app.services.brms_import_util import (
    brms_row_will_import,
    headers_have_per_row_submitted,
    resolve_row_sample_kind,
    resolve_row_submitted_at,
    summarize_brms_import_kinds,
)
from app.services.brms_reconcile import (
    attach_brms_duplicate_info,
    brms_row_to_mapped,
    summarize_duplicates,
)
from app.services.lab_experiment_service import LabExperimentService
from app.services.record_presenter import entry_mode_label
from app.services.submitted_at_util import (
    extract_submitted_at_from_shipping_meta,
    parse_submitted_at,
    resolve_dcs_submitted_at,
)
from app.services.dcs_reconcile import apply_dcs_duplicate_info
from app.services.import_prefetch import (
    load_brms_by_names,
    load_dcs_by_run_uids,
    load_zblims_pairs,
)
from app.services.import_commit_util import commit_chunk, commit_chunk_size, flush_import_progress
from app.services.import_preview_plan import compute_import_plan, merge_staged_with_ui
from app.services.import_staging import drop_staged_preview, load_staged_preview, package_preview_response
from app.services.record_change_log import log_record_change
from app.services.zblims_reconcile import apply_zblims_duplicate_info


def _resolve_commit_rows(
    rows: list[dict[str, Any]] | None,
    meta: dict[str, Any] | None,
    preview_id: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any], str | None]:
    if preview_id:
        staged = load_staged_preview(preview_id)
        if not staged:
            raise ValueError("预览已过期，请重新上传 Excel 后再导入")
        staged_rows = staged.get("rows") or []
        merged = merge_staged_with_ui(staged_rows, rows or [])
        return (
            merged,
            {**(staged.get("meta") or {}), **(meta or {})},
            preview_id,
        )
    return rows or [], meta or {}, None


def _resolve_batch_times(
    meta: dict[str, Any] | None, submitted_at_raw: str | None = None
) -> tuple[datetime, datetime]:
    """返回 (entered_at, submitted_at)。"""
    entered_at = datetime.utcnow()
    submitted_at = parse_submitted_at(submitted_at_raw) if submitted_at_raw else None
    if not submitted_at and meta:
        submitted_at = parse_submitted_at(meta.get("submitted_at"))
    if not submitted_at and meta:
        submitted_at = extract_submitted_at_from_shipping_meta(meta)
    if not submitted_at:
        submitted_at = entered_at
    return entered_at, submitted_at


def _row_id() -> str:
    return str(uuid.uuid4())[:8]


async def _dcs_run_exists(db: AsyncSession, run_uid: str) -> bool:
    r = await db.execute(
        select(DcslimsSequencingRun.id).where(DcslimsSequencingRun.run_uid == run_uid)
    )
    return r.scalar_one_or_none() is not None


async def _zblims_existing_pair(
    db: AsyncSession, customer_sample_name: str, derivative_code: str
) -> bool:
    r = await db.execute(
        select(ZblimsExtraction.id).where(
            ZblimsExtraction.derivative_code == derivative_code,
            ZblimsExtraction.customer_sample_name == customer_sample_name,
        )
    )
    return r.scalar_one_or_none() is not None


def _retest_info(row: dict[str, Any]) -> tuple[str | None, str | None, bool]:
    rid = row.get("加测样品编号 ") or row.get("加测样品编号")
    rstatus = row.get("加测状态")
    rid_s = str(rid).strip() if rid else None
    rs_s = str(rstatus).strip() if rstatus else None
    is_retest = bool(
        rid_s
        or (rs_s and rs_s not in ("不需加测",))
    )
    return rid_s, rs_s, is_retest


class ImportFlowService:
    async def preview_brms(
        self,
        db: AsyncSession,
        path: Path | None,
        rows: list[dict] | None,
        file_name: str | None,
        column_mapping: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        svc = BrmsService()
        if path:
            result = svc.parse_file(path)
            raw_rows = result.rows
            columns = [c for c in result.columns if c]
            mapping = result.column_mapping
            meta = result.meta
            fname = path.name
        else:
            raw_rows = rows or []
            columns = list(raw_rows[0].keys()) if raw_rows else []
            mapping = column_mapping or {}
            meta = {"sample_kind": "raw"}
            fname = file_name

        kind = meta.get("sample_kind") or "raw"
        if fname and "核酸" in fname and not meta.get("per_row_sample_kind"):
            kind = "nucleic"

        per_row_dates = bool(meta.get("per_row_submitted_at")) or headers_have_per_row_submitted(
            columns
        )
        per_row_kind = bool(meta.get("per_row_sample_kind")) or per_row_dates
        if per_row_dates:
            meta = {**meta, "per_row_submitted_at": True, "per_row_sample_kind": per_row_kind}

        out_rows = []
        valid = 0
        seen_names: set[str] = set()
        prefetch_names: list[str] = []
        for row in raw_rows:
            mapped = _map_row(row, mapping) if mapping else row
            name = mapped.get("sample_name") or row.get("客户样本名称")
            if name and str(name).strip():
                prefetch_names.append(str(name).strip())
        existing_by_name = await load_brms_by_names(db, prefetch_names)

        for idx, row in enumerate(raw_rows, start=1):
            mapped = _map_row(row, mapping) if mapping else row
            name = mapped.get("sample_name") or row.get("客户样本名称")
            errors = []
            if not name or not str(name).strip():
                errors.append("缺少客户样本名称")
            else:
                nm = str(name).strip()
                if nm in seen_names:
                    errors.append(f"本批 Excel 内样本名称重复: {nm}")
                else:
                    seen_names.add(nm)
            if per_row_dates and not errors:
                _, date_err = resolve_row_submitted_at(row, per_row_dates=True)
                if date_err:
                    errors.append(date_err)
            row_kind = resolve_row_sample_kind(
                row, per_row_kind=per_row_kind, default_kind=kind
            )
            item = {
                "_row_id": row.get("_row_id") or _row_id(),
                "_selected": row.get("_selected", len(errors) == 0),
                "_errors": errors,
                "_sample_kind": row_kind,
                **{k: v for k, v in row.items() if not k.startswith("_")},
            }
            if not errors:
                await attach_brms_duplicate_info(
                    db, item, mapping, row_kind, svc, existing_by_name=existing_by_name
                )
                valid += 1
            out_rows.append(item)
        parsed_submitted = extract_submitted_at_from_shipping_meta(meta)
        import_plan = compute_import_plan(
            out_rows,
            brms_row_will_import,
            kind_resolver=lambda r: resolve_row_sample_kind(
                r, per_row_kind=per_row_kind, default_kind=kind
            ),
        )
        kind_summary = summarize_brms_import_kinds(
            out_rows,
            per_row_kind=per_row_kind,
            default_kind=kind,
            will_import=brms_row_will_import,
        )
        dup_summary = summarize_duplicates(out_rows)
        payload = {
            "module": "BRMS",
            "file_name": fname,
            "columns": columns,
            "column_mapping": mapping,
            "meta": {
                **meta,
                "sample_kind": kind,
                "submitted_at": parsed_submitted.isoformat() if parsed_submitted else None,
                "kind_summary": kind_summary,
            },
            "rows": out_rows,
            "total_rows": len(out_rows),
            "valid_rows": valid,
            "duplicate_summary": dup_summary,
            "import_plan": import_plan,
        }
        return package_preview_response(payload)

    async def commit_brms(
        self,
        db: AsyncSession,
        rows: list[dict[str, Any]],
        uploaded_by: str | None,
        ignore_errors: bool,
        file_name: str | None,
        meta: dict[str, Any],
        project_id: str | None = None,
        project_name: str | None = None,
        submitted_at_raw: str | None = None,
        preview_id: str | None = None,
    ) -> ImportLog:
        rows, meta, preview_id = _resolve_commit_rows(rows, meta, preview_id)
        project = await resolve_project(db, project_id, project_name)
        per_row_dates = bool(meta.get("per_row_submitted_at"))
        per_row_kind = bool(meta.get("per_row_sample_kind"))
        entered_at, submitted_at = _resolve_batch_times(meta, submitted_at_raw)
        svc = BrmsService()
        kind = meta.get("sample_kind") or "raw"
        if file_name and "核酸" in file_name and not per_row_kind:
            kind = "nucleic"
        if per_row_dates and not submitted_at_raw and not meta.get("submitted_at"):
            first_iso = None
            for item in rows:
                if not item.get("_selected", True):
                    continue
                iso, _ = resolve_row_submitted_at(item, per_row_dates=True)
                if iso:
                    first_iso = iso
                    break
            if first_iso:
                submitted_at = parse_submitted_at(first_iso) or submitted_at
        selected = [r for r in rows if r.get("_selected", True)]
        import_types: set[str] = set()
        for item in selected:
            import_types.add(
                resolve_row_sample_kind(item, per_row_kind=per_row_kind, default_kind=kind)
            )
        log_import_type = (
            "mixed"
            if len(import_types) > 1
            else (import_types.pop() if import_types else kind)
        )
        log = ImportLog(
            module="BRMS",
            import_type=log_import_type,
            file_name=file_name,
            uploaded_by=uploaded_by,
            project_id=project.id,
            submitted_at=submitted_at,
            total_rows=len(selected),
            success_rows=0,
            failed_rows=0,
            error_details={"columns": (meta or {}).get("columns") or []} or None,
        )
        db.add(log)
        await db.flush()
        commit_names: list[str] = []
        for item in selected:
            row = {k: v for k, v in item.items() if not k.startswith("_")}
            nm = row.get("客户样本名称") or row.get("sample_name")
            if nm and str(nm).strip():
                commit_names.append(str(nm).strip())
        existing_by_name = await load_brms_by_names(db, commit_names)

        success, failed, errors = 0, 0, []
        skipped_identical, skipped_conflict = 0, 0
        rows_since_commit = 0
        chunk_sz = commit_chunk_size()
        dup_msg = (
            "库内已有该样本名称，请选择「覆盖」或「跳过」"
            if settings.import_dup_mode == "name_only"
            else "样本名称已存在且信息不一致，请选择「覆盖」或「跳过」"
        )

        for item in rows:
            if not item.get("_selected", True):
                continue
            dup_status = item.get("_dup_status", "new")
            dup_action = item.get("_dup_action")
            if dup_status == "identical" and dup_action != "overwrite":
                skipped_identical += 1
                continue
            if dup_status == "conflict":
                if dup_action == "skip":
                    skipped_conflict += 1
                    continue
                if not dup_action:
                    failed += 1
                    errors.append(
                        {"row_id": item.get("_row_id"), "message": dup_msg}
                    )
                    continue
                if dup_action != "overwrite":
                    failed += 1
                    errors.append(
                        {"row_id": item.get("_row_id"), "message": dup_msg}
                    )
                    continue
            row = {k: v for k, v in item.items() if not k.startswith("_")}
            name = row.get("客户样本名称") or row.get("sample_name")
            if not name:
                failed += 1
                errors.append({"row_id": item.get("_row_id"), "message": "缺少客户样本名称"})
                continue
            name_s = str(name).strip()
            row_kind = resolve_row_sample_kind(
                row, per_row_kind=per_row_kind, default_kind=kind
            )
            row_submitted = submitted_at
            if per_row_dates:
                iso, date_err = resolve_row_submitted_at(row, per_row_dates=True)
                if date_err:
                    failed += 1
                    errors.append(
                        {"row_id": item.get("_row_id"), "message": date_err}
                    )
                    continue
                row_submitted = parse_submitted_at(iso) or row_submitted
            mapped = brms_row_to_mapped(row, name_s)
            try:
                mode = entry_mode_label(file_name or "manual")
                is_overwrite = dup_status == "conflict" and dup_action == "overwrite"
                cached = existing_by_name.get(name_s)
                sample = await svc.upsert_from_row(
                    db,
                    mapped,
                    row_kind,
                    row,
                    file_name or "manual",
                    project_id=project.id,
                    import_log_id=log.id,
                    submitted_at=row_submitted,
                    entered_at=entered_at,
                    existing=cached,
                )
                existing_by_name[name_s] = sample
                await log_record_change(
                    db,
                    module="BRMS",
                    record_id=sample.id,
                    sample_name=sample.sample_name,
                    user_id=uploaded_by,
                    action="update" if is_overwrite else "create",
                    summary=f"{'覆盖更新' if is_overwrite else mode + '导入'}",
                    detail={"entry_mode": mode, "file_name": file_name},
                )
                success += 1
                rows_since_commit += 1
                if rows_since_commit >= chunk_sz:
                    log = await commit_chunk(
                        db,
                        log,
                        success=success,
                        failed=failed,
                        errors=errors,
                        skipped_identical=skipped_identical,
                        skipped_conflict=skipped_conflict,
                    )
                    rows_since_commit = 0
            except Exception as exc:  # noqa: BLE001
                failed += 1
                errors.append({"row_id": item.get("_row_id"), "message": str(exc)})
                if not ignore_errors:
                    await db.rollback()
                    raise

        log.uploaded_by = uploaded_by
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
        await db.refresh(log)
        drop_staged_preview(preview_id)
        return log

    async def preview_zblims(self, db: AsyncSession, path: Path | None, rows: list[dict] | None, file_name: str | None) -> dict:
        svc = ZblimsService()
        brms = BrmsService()
        if path:
            result = svc.parse_file(path)
            raw_rows = result.rows
            columns = [c for c in result.columns if c]
            fname = path.name
            meta = result.meta
        else:
            raw_rows = rows or []
            columns = list(raw_rows[0].keys()) if raw_rows else []
            fname = file_name
            meta = {}
        out_rows = []
        valid = 0
        seen_pairs: set[tuple[str, str]] = set()
        cust_names: list[str] = []
        for row in raw_rows:
            n = row.get("客户样本名称")
            if n and str(n).strip():
                cust_names.append(str(n).strip())
        brms_map = await load_brms_by_names(db, cust_names)
        zblims_map = await load_zblims_pairs(db, cust_names)

        for row in raw_rows:
            name = row.get("客户样本名称")
            deriv = row.get("衍生物编号")
            errors = []
            if not name:
                errors.append("缺少客户样本名称")
            if not deriv:
                errors.append("缺少衍生物编号")
            name_s = str(name).strip() if name else ""
            deriv_s = str(deriv).strip() if deriv else ""
            pair = (name_s, deriv_s) if name_s and deriv_s else None
            if pair:
                if pair in seen_pairs:
                    errors.append(f"本批 Excel 内重复: {name_s} / {deriv_s}")
                else:
                    seen_pairs.add(pair)
            sample = brms_map.get(name_s) if name_s else None
            if name_s and not sample:
                errors.append(f"BRMS 无此样本: {name}")
            item = {
                "_row_id": _row_id(),
                "_selected": len(errors) == 0,
                "_errors": errors,
                "_link_status": "linked" if sample else "pending",
                **row,
            }
            if not errors and pair:
                apply_zblims_duplicate_info(item, zblims_map.get(pair))
            if not errors:
                valid += 1
            out_rows.append(item)
        import_plan = compute_import_plan(out_rows, brms_row_will_import)
        payload = {
            "module": "ZBLIMS",
            "file_name": fname,
            "columns": columns,
            "meta": meta,
            "rows": out_rows,
            "total_rows": len(out_rows),
            "valid_rows": valid,
            "duplicate_summary": summarize_duplicates(out_rows),
            "import_plan": import_plan,
        }
        return package_preview_response(payload)

    async def commit_zblims(
        self,
        db: AsyncSession,
        rows: list[dict],
        uploaded_by: str | None,
        ignore_errors: bool,
        file_name: str | None,
        project_id: str | None = None,
        project_name: str | None = None,
        submitted_at_raw: str | None = None,
        meta: dict | None = None,
        preview_id: str | None = None,
    ) -> ImportLog:
        rows, meta, preview_id = _resolve_commit_rows(rows, meta, preview_id)
        project = await resolve_project(db, project_id, project_name)
        entered_at, submitted_at = _resolve_batch_times(meta, submitted_at_raw)
        batch_no = extract_batch_no(file_name or "")
        cust_names = [
            str(r.get("客户样本名称", "")).strip()
            for r in rows
            if r.get("客户样本名称")
        ]
        brms_map = await load_brms_by_names(db, cust_names)
        zblims_map = await load_zblims_pairs(db, cust_names)
        selected = [r for r in rows if r.get("_selected", True)]
        log = ImportLog(
            module="ZBLIMS",
            import_type="extraction",
            file_name=file_name,
            uploaded_by=uploaded_by,
            project_id=project.id,
            submitted_at=submitted_at,
            total_rows=len(selected),
            success_rows=0,
            failed_rows=0,
            error_details={"columns": (meta or {}).get("columns") or []} or None,
        )
        db.add(log)
        await db.flush()
        success, failed, errors = 0, 0, []
        skipped_identical, skipped_conflict = 0, 0
        seen_pairs: set[tuple[str, str]] = set()
        rows_since_commit = 0
        chunk_sz = commit_chunk_size()
        for item in rows:
            if not item.get("_selected", True):
                continue
            dup_status = item.get("_dup_status", "new")
            dup_action = item.get("_dup_action")
            if dup_status == "identical" and dup_action != "overwrite":
                skipped_identical += 1
                continue
            if dup_status == "conflict":
                if dup_action == "skip":
                    skipped_conflict += 1
                    continue
                if dup_action != "overwrite":
                    failed += 1
                    errors.append(
                        {
                            "row_id": item.get("_row_id"),
                            "message": "库内已有相同客户样本名称与衍生物编号，请选择「覆盖」或「跳过」",
                        }
                    )
                    continue
            row = {k: v for k, v in item.items() if not k.startswith("_")}
            name, deriv = row.get("客户样本名称"), row.get("衍生物编号")
            if not name or not deriv:
                failed += 1
                continue
            deriv_s = str(deriv).strip()
            name_s = str(name).strip()
            pair = (name_s, deriv_s)
            if pair in seen_pairs:
                failed += 1
                errors.append(
                    {
                        "row_id": item.get("_row_id"),
                        "message": f"本批 Excel 内重复: {name_s} / {deriv_s}",
                    }
                )
                continue
            seen_pairs.add(pair)
            sample = brms_map.get(name_s)
            if not sample and not ignore_errors:
                failed += 1
                errors.append({"row_id": item.get("_row_id"), "message": f"BRMS 无样本: {name}"})
                continue
            existing_ext = zblims_map.get(pair)
            is_overwrite = dup_status == "conflict" and dup_action == "overwrite"
            try:
                if is_overwrite and existing_ext:
                    ext = existing_ext
                    ext.sample_code = (
                        str(row["样本编号"]).strip() if row.get("样本编号") else ext.sample_code
                    )
                    ext.concentration = _to_float(row.get("浓度(ng/μL)"))
                    ext.volume = _to_float(row.get("体积(μL)"))
                    ext.total_ug = _to_float(row.get("总量(μg)"))
                    ext.rin = _to_float(row.get("RIN/RQN"))
                    ext.ratio_28s_18s = _to_float(row.get("28S/18S"))
                    ext.elution_buffer = row.get("核酸洗脱液")
                    ext.result_note = row.get("结果说明")
                    ext.raw = row
                    ext.import_log_id = log.id
                    ext.project_id = project.id
                    action = "update"
                    summary = "覆盖更新"
                else:
                    ext = ZblimsExtraction(
                        brms_sample_id=sample.id if sample else None,
                        customer_sample_name=name_s,
                        sample_code=str(row["样本编号"]).strip() if row.get("样本编号") else None,
                        derivative_code=deriv_s,
                        batch_no=batch_no,
                        concentration=_to_float(row.get("浓度(ng/μL)")),
                        volume=_to_float(row.get("体积(μL)")),
                        total_ug=_to_float(row.get("总量(μg)")),
                        rin=_to_float(row.get("RIN/RQN")),
                        ratio_28s_18s=_to_float(row.get("28S/18S")),
                        elution_buffer=row.get("核酸洗脱液"),
                        result_note=row.get("结果说明"),
                        link_status="linked" if sample else "pending",
                        project_id=project.id,
                        import_log_id=log.id,
                        submitted_at=submitted_at,
                        entered_at=entered_at,
                        raw=row,
                    )
                    db.add(ext)
                    action = "create"
                    summary = f"{entry_mode_label(file_name)}导入"
                await db.flush()
                mode = entry_mode_label(file_name)
                await log_record_change(
                    db,
                    module="ZBLIMS",
                    record_id=ext.id,
                    sample_name=ext.customer_sample_name,
                    user_id=uploaded_by,
                    action=action,
                    summary=summary,
                    detail={"entry_mode": mode, "derivative_code": ext.derivative_code},
                )
                if sample:
                    sample.status = "extracted"
                zblims_map[pair] = ext
                success += 1
                rows_since_commit += 1
                if rows_since_commit >= chunk_sz:
                    log = await commit_chunk(
                        db,
                        log,
                        success=success,
                        failed=failed,
                        errors=errors,
                        skipped_identical=skipped_identical,
                        skipped_conflict=skipped_conflict,
                    )
                    rows_since_commit = 0
            except Exception as exc:  # noqa: BLE001
                failed += 1
                errors.append({"row_id": item.get("_row_id"), "message": str(exc)})
                if not ignore_errors:
                    await db.rollback()
                    raise
        log.uploaded_by = uploaded_by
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
        await db.refresh(log)
        drop_staged_preview(preview_id)
        return log

    async def preview_dcslims(self, db: AsyncSession, path: Path | None, rows: list[dict] | None, file_name: str | None) -> dict:
        svc = DcslimsService()
        brms = BrmsService()
        if path:
            result = svc.parse_file(path)
            raw_rows = result.rows
            columns = [c for c in result.columns if c]
            fname = path.name
            meta = result.meta
        else:
            raw_rows = rows or []
            columns = list(raw_rows[0].keys()) if raw_rows else []
            fname = file_name
            meta = {}
        out_rows = []
        valid = 0
        missing_delivery = 0
        seen_uids: dict[str, str] = {}
        filtered_rows = [
            r for r in raw_rows if r.get("状态") not in settings.sequencing_skip_statuses
        ]
        run_uids = [make_dcslims_run_uid(r) for r in filtered_rows]
        sample_names = [
            str(r.get("样品名称")).strip()
            for r in filtered_rows
            if r.get("样品名称")
        ]
        brms_map = await load_brms_by_names(db, sample_names)
        dcs_map = await load_dcs_by_run_uids(db, run_uids)

        for row in filtered_rows:
            name = row.get("样品名称")
            errors = []
            if not name:
                errors.append("缺少样品名称")
            row_uid = make_dcslims_run_uid(row)
            if row_uid in seen_uids:
                errors.append(
                    f"本批 Excel 内重复测序行（与行 {seen_uids[row_uid]} 相同）"
                )
            else:
                seen_uids[row_uid] = str(len(out_rows) + 1)
            name_s = str(name).strip() if name else ""
            sample = brms_map.get(name_s) if name_s else None
            if name_s and not sample:
                errors.append(f"BRMS 无此样本: {name}")
            rid, rs, is_rt = _retest_info(row)
            _sub, used_delivery = resolve_dcs_submitted_at(row, datetime.utcnow())
            if not used_delivery:
                missing_delivery += 1
            item = {
                "_row_id": _row_id(),
                "_selected": len(errors) == 0,
                "_errors": errors,
                "_link_status": "linked" if sample else "pending",
                "_is_retest": is_rt,
                "_retest_sample_id": rid,
                "_retest_status": rs,
                "_run_uid": row_uid,
                "_delivery_time_missing": not used_delivery,
                **row,
            }
            if not errors:
                apply_dcs_duplicate_info(item, dcs_map.get(row_uid))
            if not errors:
                valid += 1
            out_rows.append(item)
        import_plan = compute_import_plan(out_rows, brms_row_will_import)
        meta = {
            **(meta or {}),
            "stats_time_basis": "交付时间",
            "missing_delivery_time": missing_delivery,
        }
        payload = {
            "module": "DCSLIMS",
            "file_name": fname,
            "columns": columns,
            "meta": meta,
            "rows": out_rows,
            "total_rows": len(out_rows),
            "valid_rows": valid,
            "missing_delivery_time": missing_delivery,
            "duplicate_summary": summarize_duplicates(out_rows),
            "import_plan": import_plan,
        }
        return package_preview_response(payload)

    async def commit_dcslims(
        self,
        db: AsyncSession,
        rows: list[dict],
        uploaded_by: str | None,
        ignore_errors: bool,
        file_name: str | None,
        project_id: str | None = None,
        project_name: str | None = None,
        submitted_at_raw: str | None = None,
        meta: dict | None = None,
        preview_id: str | None = None,
    ) -> ImportLog:
        rows, meta, preview_id = _resolve_commit_rows(rows, meta, preview_id)
        project = await resolve_project(db, project_id, project_name)
        entered_at, submitted_at = _resolve_batch_times(meta, submitted_at_raw)
        dcs = DcslimsService()
        sample_names = [
            str(r.get("样品名称", "")).strip() for r in rows if r.get("样品名称")
        ]
        brms_map = await load_brms_by_names(db, sample_names)
        run_uids = [
            str(r.get("_run_uid") or make_dcslims_run_uid({k: v for k, v in r.items() if not k.startswith("_")}))
            for r in rows
        ]
        dcs_map = await load_dcs_by_run_uids(db, run_uids)
        selected = [r for r in rows if r.get("_selected", True)]
        log = ImportLog(
            module="DCSLIMS",
            import_type="sequencing",
            file_name=file_name,
            uploaded_by=uploaded_by,
            project_id=project.id,
            submitted_at=submitted_at,
            total_rows=len(selected),
            success_rows=0,
            failed_rows=0,
            error_details={"columns": (meta or {}).get("columns") or []} or None,
        )
        db.add(log)
        await db.flush()
        success, failed, errors = 0, 0, []
        skipped_identical, skipped_conflict = 0, 0
        seen_uids: set[str] = set()
        rows_since_commit = 0
        chunk_sz = commit_chunk_size()
        for item in rows:
            if not item.get("_selected", True):
                continue
            dup_status = item.get("_dup_status", "new")
            dup_action = item.get("_dup_action")
            if dup_status == "identical" and dup_action != "overwrite":
                skipped_identical += 1
                continue
            if dup_status == "conflict":
                if dup_action == "skip":
                    skipped_conflict += 1
                    continue
                if dup_action != "overwrite":
                    failed += 1
                    errors.append(
                        {
                            "row_id": item.get("_row_id"),
                            "message": "测序记录已存在，请选择「覆盖」或「跳过」",
                        }
                    )
                    continue
            row = {k: v for k, v in item.items() if not k.startswith("_")}
            if row.get("状态") in settings.sequencing_skip_statuses:
                continue
            name = row.get("样品名称")
            if not name:
                failed += 1
                continue
            name = str(name).strip()
            run_uid = item.get("_run_uid") or make_dcslims_run_uid(row)
            if run_uid in seen_uids:
                failed += 1
                errors.append(
                    {
                        "row_id": item.get("_row_id"),
                        "message": f"本批重复测序行: {run_uid[:64]}",
                    }
                )
                continue
            seen_uids.add(run_uid)
            sample = brms_map.get(name)
            if not sample and not ignore_errors:
                failed += 1
                errors.append({"row_id": item.get("_row_id"), "message": f"BRMS 无样本: {name}"})
                continue
            existing_run = dcs_map.get(run_uid)
            is_overwrite = dup_status == "conflict" and dup_action == "overwrite"
            rid, rs, is_rt = _retest_info(row)
            row_submitted, _used_delivery = resolve_dcs_submitted_at(row, entered_at)
            try:
                if is_overwrite and existing_run:
                    run = existing_run
                    run.production_sample_id = row.get("生产样品编号")
                    run.data_file_name = row.get("数据文件名称")
                    run.library_code = row.get("文库号")
                    run.barcode = (
                        str(row.get("Barcode号")) if row.get("Barcode号") is not None else None
                    )
                    run.task_order_no = row.get("任务单号")
                    run.delivery_status = row.get("状态")
                    run.project_code = row.get("项目编号")
                    run.project_name = row.get("项目名称")
                    run.platform = (
                        str(row.get("测序平台")).strip()
                        if row.get("测序平台") is not None
                        else None
                    )
                    run.seq_type = row.get("测序类型")
                    run.q30_percent = _to_float(row.get(">Q30%(total)"))
                    run.raw_data_gb = _to_float(row.get("BaseNum"))
                    run.is_retest = is_rt
                    run.retest_sample_id = rid
                    run.retest_status = rs
                    run.raw = row
                    run.import_log_id = log.id
                    run.project_id = project.id
                    run.submitted_at = row_submitted
                    action = "update"
                    summary = "覆盖更新"
                else:
                    run_index = await dcs._next_run_index(db, sample.id if sample else None, name)
                    run = DcslimsSequencingRun(
                        run_uid=run_uid,
                        brms_sample_id=sample.id if sample else None,
                        sample_name=name,
                        run_index=run_index,
                        is_retest=is_rt,
                        retest_sample_id=rid,
                        retest_status=rs,
                        production_sample_id=row.get("生产样品编号"),
                        data_file_name=row.get("数据文件名称"),
                        library_code=row.get("文库号"),
                        barcode=str(row.get("Barcode号"))
                        if row.get("Barcode号") is not None
                        else None,
                        task_order_no=row.get("任务单号"),
                        delivery_status=row.get("状态"),
                        project_code=row.get("项目编号"),
                        project_name=row.get("项目名称"),
                        platform=str(row.get("测序平台")).strip()
                        if row.get("测序平台") is not None
                        else None,
                        seq_type=row.get("测序类型"),
                        q30_percent=_to_float(row.get(">Q30%(total)")),
                        raw_data_gb=_to_float(row.get("BaseNum")),
                        link_status="linked" if sample else "pending",
                        project_id=project.id,
                        import_log_id=log.id,
                        submitted_at=row_submitted,
                        entered_at=entered_at,
                        raw=row,
                    )
                    db.add(run)
                    action = "create"
                    summary = f"{entry_mode_label(file_name)}导入"
                await db.flush()
                mode = entry_mode_label(file_name)
                await log_record_change(
                    db,
                    module="DCSLIMS",
                    record_id=run.id,
                    sample_name=run.sample_name,
                    user_id=uploaded_by,
                    action=action,
                    summary=summary,
                    detail={"entry_mode": mode, "run_uid": run.run_uid},
                )
                if sample:
                    sample.status = "sequenced"
                dcs_map[run_uid] = run
                success += 1
                rows_since_commit += 1
                if rows_since_commit >= chunk_sz:
                    log = await commit_chunk(
                        db,
                        log,
                        success=success,
                        failed=failed,
                        errors=errors,
                        skipped_identical=skipped_identical,
                        skipped_conflict=skipped_conflict,
                    )
                    rows_since_commit = 0
            except Exception as exc:  # noqa: BLE001
                failed += 1
                errors.append({"row_id": item.get("_row_id"), "message": str(exc)})
                if not ignore_errors:
                    await db.rollback()
                    raise
        log.uploaded_by = uploaded_by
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
        await db.refresh(log)
        drop_staged_preview(preview_id)
        return log

    async def manual_brms(
        self,
        db: AsyncSession,
        data: dict[str, Any],
        project_id: str | None = None,
        project_name: str | None = None,
        submitted_at_raw: str | None = None,
        uploaded_by: str | None = None,
    ) -> BrmsSample:
        project = await resolve_project(db, project_id, project_name)
        entered_at, submitted_at = _resolve_batch_times(None, submitted_at_raw or data.get("submitted_at"))
        log = ImportLog(
            module="BRMS",
            import_type=data.get("sample_kind", "raw"),
            file_name="manual",
            uploaded_by=uploaded_by,
            project_id=project.id,
            submitted_at=submitted_at,
            total_rows=1,
            success_rows=1,
            failed_rows=0,
        )
        db.add(log)
        await db.flush()
        svc = BrmsService()
        name = data.get("sample_name") or data.get("客户样本名称")
        if not name:
            raise ValueError("缺少 sample_name")
        kind = data.get("sample_kind", "raw")
        sample = await svc.upsert_from_row(
            db,
            {**data, "sample_name": str(name).strip()},
            kind,
            data,
            "manual",
            project_id=project.id,
            import_log_id=log.id,
            submitted_at=submitted_at,
            entered_at=entered_at,
        )
        await log_record_change(
            db,
            module="BRMS",
            record_id=sample.id,
            sample_name=sample.sample_name,
            user_id=uploaded_by,
            action="create",
            summary="手动录入",
            detail={"entry_mode": "手动录入"},
        )
        return sample

    async def preview_labexp(
        self,
        db: AsyncSession,
        path: Path,
        file_name: str | None = None,
    ) -> dict[str, Any]:
        svc = LabExperimentService()
        parsed = svc.importer.parse(path)
        brms_map, proj_map = await svc.prefetch_context(db)
        columns = parsed.columns
        out_rows: list[dict] = []
        skipped = 0
        for row in parsed.rows:
            fields, errors = await svc.validate_row(db, row, brms_map, proj_map)
            if not fields:
                skipped += 1
                out_rows.append(
                    {
                        "_row_id": str(uuid.uuid4()),
                        "_selected": False,
                        "_errors": errors or ["不在 BRMS 库内，已跳过"],
                        **row,
                    }
                )
                continue
            out_rows.append(
                {
                    "_row_id": str(uuid.uuid4()),
                    "_selected": len(errors) == 0,
                    "_errors": errors,
                    **row,
                }
            )
        payload = {
            "module": "LABEXP",
            "file_name": file_name or path.name,
            "columns": columns,
            "meta": {**(parsed.meta or {}), "columns": columns},
            "rows": out_rows,
            "total_rows": len(parsed.rows),
            "valid_rows": sum(1 for r in out_rows if not r.get("_errors")),
            "skipped_not_in_brms": skipped,
            "import_plan": compute_import_plan(
                out_rows,
                lambda r: bool(r.get("_selected", True)) and not (r.get("_errors") or []),
            ),
        }
        return package_preview_response(payload)

    async def commit_labexp(
        self,
        db: AsyncSession,
        rows: list[dict],
        uploaded_by: str | None,
        ignore_errors: bool,
        file_name: str | None,
        project_id: str | None = None,
        project_name: str | None = None,
        submitted_at_raw: str | None = None,
        meta: dict | None = None,
        preview_id: str | None = None,
    ) -> ImportLog:
        rows, meta, preview_id = _resolve_commit_rows(rows, meta, preview_id)
        entered_at, submitted_at = _resolve_batch_times(meta, submitted_at_raw)
        svc = LabExperimentService()
        brms_map, proj_map = await svc.prefetch_context(db)
        log = ImportLog(
            module="LABEXP",
            import_type="labexp",
            file_name=file_name,
            uploaded_by=uploaded_by,
            project_id=project_id,
            submitted_at=submitted_at,
            total_rows=len(rows),
            success_rows=0,
            failed_rows=0,
            error_details={"columns": (meta or {}).get("columns") or []},
        )
        db.add(log)
        await db.flush()
        ok = 0
        fail = 0
        for row in rows:
            if not row.get("_selected"):
                fail += 1
                continue
            fields, errors = await svc.validate_row(db, row, brms_map, proj_map)
            if errors and not ignore_errors:
                fail += 1
                continue
            if not fields:
                fail += 1
                continue
            rec = svc.record_from_fields(
                fields,
                import_log_id=log.id,
                submitted_at=submitted_at,
                entered_at=entered_at,
            )
            db.add(rec)
            ok += 1
        log.success_rows = ok
        log.failed_rows = fail
        await db.flush()
        drop_staged_preview(preview_id)
        return log
