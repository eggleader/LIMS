"""导入预览/提交：批量预取，避免 N+1 查询。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BrmsSample, DcslimsSequencingRun, ZblimsExtraction

_CHUNK = 400


def _chunks(items: list[str], size: int = _CHUNK) -> list[list[str]]:
    if not items:
        return []
    return [items[i : i + size] for i in range(0, len(items), size)]


async def load_brms_by_names(db: AsyncSession, names: list[str]) -> dict[str, BrmsSample]:
    unique = list({str(n).strip() for n in names if n and str(n).strip()})
    out: dict[str, BrmsSample] = {}
    for part in _chunks(unique):
        r = await db.execute(select(BrmsSample).where(BrmsSample.sample_name.in_(part)))
        for s in r.scalars().all():
            out[s.sample_name] = s
    return out


async def load_zblims_pairs(
    db: AsyncSession, customer_names: list[str]
) -> dict[tuple[str, str], ZblimsExtraction]:
    unique = list({str(n).strip() for n in customer_names if n and str(n).strip()})
    out: dict[tuple[str, str], ZblimsExtraction] = {}
    for part in _chunks(unique):
        r = await db.execute(
            select(ZblimsExtraction).where(ZblimsExtraction.customer_sample_name.in_(part))
        )
        for e in r.scalars().all():
            key = (str(e.customer_sample_name).strip(), str(e.derivative_code).strip())
            out[key] = e
    return out


async def load_dcs_by_run_uids(
    db: AsyncSession, run_uids: list[str]
) -> dict[str, DcslimsSequencingRun]:
    unique = list({str(u).strip() for u in run_uids if u and str(u).strip()})
    out: dict[str, DcslimsSequencingRun] = {}
    for part in _chunks(unique):
        r = await db.execute(
            select(DcslimsSequencingRun).where(DcslimsSequencingRun.run_uid.in_(part))
        )
        for run in r.scalars().all():
            out[run.run_uid] = run
    return out
