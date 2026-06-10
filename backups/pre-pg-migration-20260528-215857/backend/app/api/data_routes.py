from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import get_current_user
from app.db import get_db
from app.models import Extraction, Project, Sample, SequencingRun, User
from app.seed import seed_from_excel_files

router = APIRouter(prefix="/api", tags=["data"])

IMPORT_FIELDS = {
    "sample": [
        "sample_name",
        "sample_code",
        "host_species",
        "tissue_type",
        "collection_date",
        "volume",
        "region",
        "habitat",
        "notes",
    ],
    "nucleic": ["sample_name", "concentration", "host_species", "tissue_type"],
    "extraction": [
        "sample_code",
        "sample_name",
        "derivative_code",
        "concentration",
        "volume",
        "rin",
        "result_note",
    ],
    "sequencing": [
        "sample_name",
        "library_code",
        "production_sample_id",
        "data_file_name",
        "delivery_status",
        "platform",
        "q30_total",
    ],
}


@router.get("/meta/import-fields")
async def import_fields(_user: User = Depends(get_current_user)):
    return IMPORT_FIELDS


@router.get("/projects")
async def list_projects(db: AsyncSession = Depends(get_db), _user: User = Depends(get_current_user)):
    r = await db.execute(
        select(Project, func.count(Sample.id))
        .outerjoin(Sample, Sample.project_id == Project.id)
        .group_by(Project.id)
        .order_by(Project.created_at.desc())
    )
    return [
        {
            "id": proj.id,
            "code": proj.code,
            "name": proj.name,
            "description": proj.description,
            "sample_count": cnt,
        }
        for proj, cnt in r.all()
    ]


@router.get("/samples")
async def list_samples(
    project_id: str | None = None,
    status: str | None = None,
    q: str | None = None,
    limit: int = Query(100, le=500),
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    stmt = select(Sample).options(selectinload(Sample.project)).order_by(Sample.updated_at.desc())
    count_stmt = select(func.count()).select_from(Sample)
    if project_id:
        stmt = stmt.where(Sample.project_id == project_id)
        count_stmt = count_stmt.where(Sample.project_id == project_id)
    if status:
        stmt = stmt.where(Sample.status == status)
        count_stmt = count_stmt.where(Sample.status == status)
    if q:
        like = f"%{q}%"
        flt = (Sample.sample_name.ilike(like)) | (Sample.sample_code.ilike(like))
        stmt = stmt.where(flt)
        count_stmt = count_stmt.where(flt)
    total = (await db.execute(count_stmt)).scalar() or 0
    r = await db.execute(stmt.offset(offset).limit(limit))
    items = [
        {
            "id": s.id,
            "project_id": s.project_id,
            "project_name": s.project.name if s.project else None,
            "sample_code": s.sample_code,
            "sample_name": s.sample_name,
            "host_species": s.host_species,
            "tissue_type": s.tissue_type,
            "status": s.status,
            "region": s.region,
            "updated_at": s.updated_at.isoformat(),
        }
        for s in r.scalars().all()
    ]
    return {"total": total, "items": items}


@router.get("/samples/{sample_id}")
async def sample_detail(
    sample_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    s = await db.get(
        Sample,
        sample_id,
        options=[
            selectinload(Sample.extractions),
            selectinload(Sample.sequencing_runs),
            selectinload(Sample.project),
        ],
    )
    if not s:
        from fastapi import HTTPException
        raise HTTPException(404, "样本不存在")
    return {
        "id": s.id,
        "sample_name": s.sample_name,
        "sample_code": s.sample_code,
        "host_species": s.host_species,
        "tissue_type": s.tissue_type,
        "status": s.status,
        "project": {"id": s.project.id, "name": s.project.name} if s.project else None,
        "extractions": [
            {
                "id": e.id,
                "concentration": e.concentration,
                "volume": e.volume,
                "rin": e.rin,
                "derivative_code": e.derivative_code,
            }
            for e in s.extractions
        ],
        "sequencing_runs": [
            {
                "id": r.id,
                "data_file_name": r.data_file_name,
                "platform": r.platform,
                "q30_percent": r.q30_percent,
                "delivery_status": r.delivery_status,
            }
            for r in s.sequencing_runs
        ],
    }


@router.post("/admin/seed")
async def admin_seed(db: AsyncSession = Depends(get_db), _user: User = Depends(get_current_user)):
    if _user.role != "admin":
        from fastapi import HTTPException
        raise HTTPException(403, "需要管理员权限")
    return await seed_from_excel_files(db)
