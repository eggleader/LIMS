"""文件转换工具：华大送样表 → BRMS 入库表。"""

from __future__ import annotations

import base64
import os
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from app.auth import get_current_user
from app.models import User
from app.schemas.conversion_schemas import (
    AnalyzeResponse,
    ContainerOptions,
    ConvertResultMeta,
    ConvertSplitResponse,
    TemplateInfo,
)
from app.services import brms_inbound_conversion as conv
from app.services.brms_inbound_conversion import NO_TEMPLATE_HINT
from app.utils.upload import save_upload

router = APIRouter(prefix="/api/conversion", tags=["conversion"])


@router.get("/templates", response_model=list[TemplateInfo])
async def list_templates(
    container_type: str | None = None,
    container_spec: str | None = None,
    sample_type: str | None = None,
    species_name: str | None = None,
    _user: User = Depends(get_current_user),
):
    """列出（或按条件筛选）BRMS 入库模板。"""
    items = conv.filter_templates(
        container_type=container_type or None,
        container_spec=container_spec or None,
        sample_type=sample_type or None,
        species_name=species_name or None,
    )
    return [conv.template_to_dict(t) for t in items]


@router.get("/container-options", response_model=ContainerOptions)
async def container_options(_user: User = Depends(get_current_user)):
    return conv.list_container_options()


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_sample_file(
    file: UploadFile = File(...),
    _user: User = Depends(get_current_user),
):
    """上传送样表，自动识别分组与候选入库模板。"""
    path = await save_upload(file)
    try:
        result = conv.analyze_source_file(path)
        result["file_name"] = file.filename or path.name
        return result
    except Exception as exc:
        raise HTTPException(400, f"解析失败: {exc}") from exc
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


@router.post("/convert", response_model=ConvertResultMeta)
async def convert_sample_file(
    file: UploadFile = File(...),
    template_file: str = Form(...),
    only_matching_rows: bool = Form(True),
    _user: User = Depends(get_current_user),
):
    """按选定模板转换；返回入库文件（base64）及 BRMS 上传/运输信息指引。"""
    if not template_file or not conv.get_template(template_file):
        raise HTTPException(400, f"无效模板: {template_file}。{NO_TEMPLATE_HINT}")

    path = await save_upload(file)
    try:
        content, meta = conv.convert_to_inbound(
            path,
            template_file,
            only_matching_rows=only_matching_rows,
        )
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, f"转换失败: {exc}") from exc
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass

    return {
        "template_file": meta["template_file"],
        "template_id": meta["template_id"],
        "output_file": meta["output_file"],
        "converted_rows": meta["converted_rows"],
        "skipped_rows": meta["skipped_rows"],
        "warnings": meta.get("warnings") or [],
        "content_base64": base64.b64encode(content).decode("ascii"),
        "guide": meta["guide"],
    }


@router.post("/convert-split", response_model=ConvertSplitResponse)
async def convert_split_sample_file(
    file: UploadFile = File(...),
    _user: User = Depends(get_current_user),
):
    """按样本分组自动拆分，生成多个入库表（含 zip）及各自 BRMS 上传建议。"""
    path = await save_upload(file)
    try:
        return conv.convert_split(path)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, f"拆分转换失败: {exc}") from exc
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


@router.get("/templates/{file_name}/download")
async def download_template(
    file_name: str,
    _user: User = Depends(get_current_user),
):
    """下载原始入库模板（可选）。"""
    t = conv.get_template(file_name)
    if not t:
        raise HTTPException(404, "模板不存在")
    data = Path(t.path).read_bytes()
    disposition = f"attachment; filename*=UTF-8''{quote(t.file_name)}"
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": disposition},
    )
