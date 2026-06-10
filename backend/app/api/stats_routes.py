from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, extract
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_db
from app.models import Analysis, Project, Sample, SequencingRun, User

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("/summary")
async def stats_summary(
    project_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    def cnt(model, *filters):
        q = select(func.count()).select_from(model)
        for f in filters:
            q = q.where(f)
        return q

    sample_filters = []
    seq_filters = []
    if project_id:
        sample_filters.append(Sample.project_id == project_id)
        seq_filters.append(
            SequencingRun.sample_id.in_(select(Sample.id).where(Sample.project_id == project_id))
        )

    samples = (await db.execute(cnt(Sample, *sample_filters))).scalar() or 0
    sequencing = (await db.execute(cnt(SequencingRun, *seq_filters))).scalar() or 0
    analyses = (await db.execute(cnt(Analysis))).scalar() or 0
    projects = (await db.execute(cnt(Project))).scalar() or 0
    pending_analysis = max(sequencing - analyses, 0)

    status_stmt = select(Sample.status, func.count()).group_by(Sample.status)
    if project_id:
        status_stmt = status_stmt.where(Sample.project_id == project_id)
    status_r = await db.execute(status_stmt)

    return {
        "projects": projects,
        "samples": samples,
        "sequencing_runs": sequencing,
        "analyses": analyses,
        "pending_analysis": pending_analysis,
        "samples_by_status": {s: c for s, c in status_r.all()},
    }


@router.get("/timeseries")
async def stats_timeseries(
    project_id: str | None = None,
    granularity: str = Query("month", pattern="^(month|day)$"),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    part = extract("month", Sample.created_at) if granularity == "month" else extract("day", Sample.created_at)
    year_part = extract("year", Sample.created_at)
    stmt = (
        select(year_part, part, func.count())
        .select_from(Sample)
        .group_by(year_part, part)
        .order_by(year_part, part)
    )
    if project_id:
        stmt = stmt.where(Sample.project_id == project_id)
    rows = (await db.execute(stmt)).all()
    labels, values = [], []
    for y, m, c in rows:
        if granularity == "month":
            labels.append(f"{int(y)}-{int(m):02d}")
        else:
            labels.append(f"{int(y)}-{int(m):02d}")
        values.append(c)
    return {"labels": labels, "samples": values}


@router.get("/by_host")
async def stats_by_host(
    project_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    stmt = (
        select(Sample.host_species, func.count())
        .where(Sample.host_species.isnot(None))
        .group_by(Sample.host_species)
        .order_by(func.count().desc())
        .limit(15)
    )
    if project_id:
        stmt = stmt.where(Sample.project_id == project_id)
    rows = (await db.execute(stmt)).all()
    return {
        "labels": [r[0] or "未知" for r in rows],
        "values": [r[1] for r in rows],
    }


@router.get("/by_project")
async def stats_by_project(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    stmt = (
        select(Project.name, func.count(Sample.id))
        .join(Sample, Sample.project_id == Project.id, isouter=True)
        .group_by(Project.id)
        .order_by(func.count(Sample.id).desc())
    )
    rows = (await db.execute(stmt)).all()
    return {"labels": [r[0] for r in rows], "values": [r[1] for r in rows]}
