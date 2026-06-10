"""样本枢纽：跨模块关联查询（不限于单一客户样本名称）。"""

from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import filter_stmt_by_projects
from app.models import BrmsSample, DcslimsSequencingRun, ZblimsExtraction
from app.services.dcs_record_sync import DCS_DELIVERY_TERMINATED
from app.services.record_change_log import list_sample_change_logs
from app.services.record_presenter import serialize_brms_list, serialize_dcslims_list, serialize_zblims_list

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.I,
)


def _project_brief(p) -> dict | None:
    if not p:
        return None
    return {"id": p.id, "name": p.name, "color": p.color}


async def _find_brms_seeds(db: AsyncSession, q: str, allowed_ids: list[str] | None) -> list[BrmsSample]:
    stmt = select(BrmsSample).options(selectinload(BrmsSample.project))
    stmt = filter_stmt_by_projects(stmt, BrmsSample, allowed_ids)
    if _UUID_RE.match(q):
        stmt = stmt.where(BrmsSample.id == q)
    else:
        stmt = stmt.where(
            or_(
                BrmsSample.sample_name == q,
                BrmsSample.sample_name.ilike(f"%{q}%"),
            )
        )
    r = await db.execute(stmt.limit(20))
    return list(r.scalars().unique().all())


async def _find_zblims_seeds(db: AsyncSession, q: str, allowed_ids: list[str] | None) -> list[ZblimsExtraction]:
    stmt = select(ZblimsExtraction).options(selectinload(ZblimsExtraction.project))
    stmt = filter_stmt_by_projects(stmt, ZblimsExtraction, allowed_ids)
    if _UUID_RE.match(q):
        stmt = stmt.where(ZblimsExtraction.id == q)
    else:
        stmt = stmt.where(
            or_(
                ZblimsExtraction.customer_sample_name == q,
                ZblimsExtraction.customer_sample_name.ilike(f"%{q}%"),
                ZblimsExtraction.derivative_code == q,
                ZblimsExtraction.sample_code == q,
            )
        )
    r = await db.execute(stmt.order_by(ZblimsExtraction.entered_at.desc()).limit(50))
    return list(r.scalars().all())


async def _find_dcs_seeds(db: AsyncSession, q: str, allowed_ids: list[str] | None) -> list[DcslimsSequencingRun]:
    stmt = select(DcslimsSequencingRun).options(selectinload(DcslimsSequencingRun.project))
    stmt = filter_stmt_by_projects(stmt, DcslimsSequencingRun, allowed_ids)
    if _UUID_RE.match(q):
        stmt = stmt.where(DcslimsSequencingRun.id == q)
    else:
        stmt = stmt.where(
            or_(
                DcslimsSequencingRun.sample_name == q,
                DcslimsSequencingRun.sample_name.ilike(f"%{q}%"),
                DcslimsSequencingRun.run_uid == q,
                DcslimsSequencingRun.production_sample_id == q,
                DcslimsSequencingRun.library_code == q,
                DcslimsSequencingRun.retest_sample_id == q,
            )
        )
    r = await db.execute(stmt.order_by(DcslimsSequencingRun.run_index).limit(50))
    return list(r.scalars().all())


async def _expand_zblims(
    db: AsyncSession,
    seeds: list[ZblimsExtraction],
    allowed_ids: list[str] | None,
) -> list[ZblimsExtraction]:
    if not seeds:
        return []
    names = {s.customer_sample_name.strip() for s in seeds if s.customer_sample_name}
    derivs = {s.derivative_code.strip() for s in seeds if s.derivative_code}
    brms_ids = {s.brms_sample_id for s in seeds if s.brms_sample_id}
    codes = {s.sample_code.strip() for s in seeds if s.sample_code}

    conds = []
    if names:
        conds.append(ZblimsExtraction.customer_sample_name.in_(names))
    if derivs:
        conds.append(ZblimsExtraction.derivative_code.in_(derivs))
    if brms_ids:
        conds.append(ZblimsExtraction.brms_sample_id.in_(brms_ids))
    if codes:
        conds.append(ZblimsExtraction.sample_code.in_(codes))
    if not conds:
        return seeds

    stmt = (
        select(ZblimsExtraction)
        .options(selectinload(ZblimsExtraction.project))
        .where(or_(*conds))
        .order_by(ZblimsExtraction.derivative_code, ZblimsExtraction.entered_at.desc())
    )
    stmt = filter_stmt_by_projects(stmt, ZblimsExtraction, allowed_ids)
    r = await db.execute(stmt)
    by_id = {s.id: s for s in seeds}
    for row in r.scalars().all():
        by_id[row.id] = row
    return list(by_id.values())


async def _expand_dcs(
    db: AsyncSession,
    seeds: list[DcslimsSequencingRun],
    zblims: list[ZblimsExtraction],
    brms: BrmsSample | None,
    allowed_ids: list[str] | None,
) -> list[DcslimsSequencingRun]:
    names: set[str] = set()
    brms_ids: set[str] = set()
    prod_ids: set[str] = set()

    for s in seeds:
        if s.sample_name:
            names.add(s.sample_name.strip())
        if s.brms_sample_id:
            brms_ids.add(s.brms_sample_id)
        if s.production_sample_id:
            prod_ids.add(str(s.production_sample_id).strip())
        if s.retest_sample_id:
            prod_ids.add(str(s.retest_sample_id).strip())

    for z in zblims:
        if z.customer_sample_name:
            names.add(z.customer_sample_name.strip())
        if z.brms_sample_id:
            brms_ids.add(z.brms_sample_id)
        if z.sample_code:
            prod_ids.add(z.sample_code.strip())
        if z.derivative_code:
            prod_ids.add(z.derivative_code.strip())

    if brms:
        names.add(brms.sample_name.strip())
        brms_ids.add(brms.id)

    conds = []
    if names:
        conds.append(DcslimsSequencingRun.sample_name.in_(names))
    if brms_ids:
        conds.append(DcslimsSequencingRun.brms_sample_id.in_(brms_ids))
    if prod_ids:
        conds.append(
            or_(
                DcslimsSequencingRun.production_sample_id.in_(prod_ids),
                DcslimsSequencingRun.retest_sample_id.in_(prod_ids),
                DcslimsSequencingRun.library_code.in_(prod_ids),
            )
        )
    if not conds:
        return seeds

    stmt = (
        select(DcslimsSequencingRun)
        .options(selectinload(DcslimsSequencingRun.project))
        .where(or_(*conds))
        .order_by(DcslimsSequencingRun.sample_name, DcslimsSequencingRun.run_index)
    )
    stmt = filter_stmt_by_projects(stmt, DcslimsSequencingRun, allowed_ids)
    r = await db.execute(stmt)
    by_id = {s.id: s for s in seeds}
    for row in r.scalars().all():
        by_id[row.id] = row
    return list(by_id.values())


def _relation_summary(zblims: list[ZblimsExtraction], dcslims: list[DcslimsSequencingRun]) -> dict[str, Any]:
    z_names = sorted({z.customer_sample_name for z in zblims if z.customer_sample_name})
    z_derivs = sorted({z.derivative_code for z in zblims if z.derivative_code})
    d_names = sorted({d.sample_name for d in dcslims if d.sample_name})
    mixed_derivs = [d for d in z_derivs if sum(1 for z in zblims if z.derivative_code == d) > 1]
    multi_deriv_names = [
        n
        for n in z_names
        if sum(1 for z in zblims if z.customer_sample_name == n) > 1
    ]
    return {
        "customer_sample_names": z_names,
        "derivative_codes": z_derivs,
        "dcs_sample_names": d_names,
        "mixed_derivative_codes": mixed_derivs,
        "multi_extraction_names": multi_deriv_names,
    }


async def hub_lookup(
    db: AsyncSession,
    query: str,
    allowed_ids: list[str] | None,
    *,
    module_hint: str | None = None,
) -> dict[str, Any]:
    q = query.strip()
    if not q:
        raise HTTPException(400, "请输入样本名称、衍生物编号、样本编号或记录 ID")

    hint = (module_hint or "auto").lower()
    brms_list: list[BrmsSample] = []
    z_seeds: list[ZblimsExtraction] = []
    d_seeds: list[DcslimsSequencingRun] = []
    matched_via: list[str] = []

    if hint in ("auto", "brms"):
        brms_list = await _find_brms_seeds(db, q, allowed_ids)
        if brms_list:
            matched_via.append("brms")
    if hint in ("auto", "zblims"):
        z_seeds = await _find_zblims_seeds(db, q, allowed_ids)
        if z_seeds:
            matched_via.append("zblims")
    if hint in ("auto", "dcslims", "dcs"):
        d_seeds = await _find_dcs_seeds(db, q, allowed_ids)
        if d_seeds:
            matched_via.append("dcslims")

    if not brms_list and not z_seeds and not d_seeds:
        raise HTTPException(404, f"未找到与「{q}」相关的记录")

    brms: BrmsSample | None = brms_list[0] if brms_list else None
    if not brms and z_seeds and z_seeds[0].brms_sample_id:
        r = await db.execute(
            select(BrmsSample)
            .where(BrmsSample.id == z_seeds[0].brms_sample_id)
            .options(selectinload(BrmsSample.project))
        )
        brms = r.scalar_one_or_none()
    if not brms and d_seeds and d_seeds[0].brms_sample_id:
        r = await db.execute(
            select(BrmsSample)
            .where(BrmsSample.id == d_seeds[0].brms_sample_id)
            .options(selectinload(BrmsSample.project))
        )
        brms = r.scalar_one_or_none()
    if not brms:
        for name in {z.customer_sample_name for z in z_seeds} | {d.sample_name for d in d_seeds}:
            if not name:
                continue
            r = await db.execute(
                select(BrmsSample)
                .where(BrmsSample.sample_name == name.strip())
                .options(selectinload(BrmsSample.project))
            )
            brms = r.scalar_one_or_none()
            if brms:
                break

    zblims = await _expand_zblims(db, z_seeds, allowed_ids)
    if brms and not z_seeds:
        stmt = (
            select(ZblimsExtraction)
            .options(selectinload(ZblimsExtraction.project))
            .where(
                or_(
                    ZblimsExtraction.brms_sample_id == brms.id,
                    ZblimsExtraction.customer_sample_name == brms.sample_name,
                )
            )
        )
        stmt = filter_stmt_by_projects(stmt, ZblimsExtraction, allowed_ids)
        r = await db.execute(stmt.order_by(ZblimsExtraction.entered_at.desc()))
        zblims = await _expand_zblims(db, list(r.scalars().all()), allowed_ids)

    dcslims = await _expand_dcs(db, d_seeds, zblims, brms, allowed_ids)
    if brms and not d_seeds:
        stmt = (
            select(DcslimsSequencingRun)
            .options(selectinload(DcslimsSequencingRun.project))
            .where(
                or_(
                    DcslimsSequencingRun.brms_sample_id == brms.id,
                    DcslimsSequencingRun.sample_name == brms.sample_name,
                )
            )
        )
        stmt = filter_stmt_by_projects(stmt, DcslimsSequencingRun, allowed_ids)
        r = await db.execute(stmt.order_by(DcslimsSequencingRun.run_index))
        dcslims = await _expand_dcs(db, list(r.scalars().all()), zblims, brms, allowed_ids)

    primary_name = (
        brms.sample_name
        if brms
        else (zblims[0].customer_sample_name if zblims else (dcslims[0].sample_name if dcslims else q))
    )

    projects_seen: dict[str, dict] = {}
    for p in (
        ([brms.project] if brms else [])
        + [e.project for e in zblims]
        + [s.project for s in dcslims]
    ):
        if p and p.id not in projects_seen:
            projects_seen[p.id] = _project_brief(p)

    brms_view = None
    if brms:
        brms_view = (await serialize_brms_list(db, [brms]))[0]
        brms_view["project"] = _project_brief(brms.project)

    zblims_items = await serialize_zblims_list(db, zblims)
    dcslims_items = await serialize_dcslims_list(db, dcslims)
    for item, ent in zip(zblims_items, zblims, strict=True):
        item["project"] = _project_brief(ent.project)
    for item, ent in zip(dcslims_items, dcslims, strict=True):
        item["project"] = _project_brief(ent.project)

    log_names = list(
        {primary_name}
        | {z.customer_sample_name for z in zblims if z.customer_sample_name}
        | {d.sample_name for d in dcslims if d.sample_name}
    )
    change_logs: list[dict] = []
    seen_log: set[str] = set()
    for nm in log_names:
        for row in await list_sample_change_logs(db, nm, brms.id if brms else None):
            if row["id"] in seen_log:
                continue
            seen_log.add(row["id"])
            change_logs.append(row)
    change_logs.sort(key=lambda x: x.get("created_at") or "", reverse=True)

    relations = _relation_summary(zblims, dcslims)
    zbl_deriv_n = len({z.derivative_code.strip() for z in zblims if z.derivative_code and str(z.derivative_code).strip()})
    dcs_prod_n = len(
        {
            str(d.production_sample_id).strip()
            for d in dcslims
            if d.production_sample_id
            and str(d.production_sample_id).strip()
            and d.delivery_status != DCS_DELIVERY_TERMINATED
        }
    )

    return {
        "query": q,
        "matched_via": matched_via,
        "sample_name": primary_name,
        "relations": relations,
        "projects": list(projects_seen.values()),
        "summary": {
            "zblims_rows": len(zblims),
            "zblims_count": zbl_deriv_n,
            "dcslims_rows": len(dcslims),
            "dcslims_count": dcs_prod_n,
            "retest_count": sum(1 for s in dcslims if s.is_retest),
            "delivered_count": sum(1 for s in dcslims if s.delivery_status == "已交付"),
        },
        "brms": brms_view,
        "change_logs": change_logs[:100],
        "zblims": {"count": len(zblims_items), "items": zblims_items},
        "dcslims": {"count": len(dcslims_items), "items": dcslims_items},
    }


async def hub_search_suggestions(
    db: AsyncSession,
    q: str,
    limit: int = 20,
    allowed_ids: list[str] | None = None,
) -> list[dict[str, str]]:
    """自动完成：样本名、衍生物编号、样本编号等。"""
    q = q.strip()
    if not q:
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(value: str, kind: str, label: str) -> None:
        v = value.strip()
        key = f"{kind}:{v}"
        if not v or key in seen:
            return
        seen.add(key)
        out.append({"value": v, "kind": kind, "label": label})

    stmt = select(BrmsSample.sample_name).order_by(BrmsSample.sample_name)
    stmt = filter_stmt_by_projects(stmt, BrmsSample, allowed_ids)
    stmt = stmt.where(BrmsSample.sample_name.ilike(f"%{q}%"))
    r = await db.execute(stmt.limit(limit))
    for (name,) in r.all():
        add(name, "brms", f"BRMS · {name}")

    zstmt = select(ZblimsExtraction)
    zstmt = filter_stmt_by_projects(zstmt, ZblimsExtraction, allowed_ids)
    zstmt = zstmt.where(
        or_(
            ZblimsExtraction.customer_sample_name.ilike(f"%{q}%"),
            ZblimsExtraction.derivative_code.ilike(f"%{q}%"),
            ZblimsExtraction.sample_code.ilike(f"%{q}%"),
        )
    )
    r = await db.execute(zstmt.limit(limit * 2))
    for row in r.scalars().all():
        cname, deriv, code = row.customer_sample_name, row.derivative_code, row.sample_code
        if cname and q.lower() in cname.lower():
            add(cname, "zblims_name", f"客户样本 · {cname}")
        if deriv and q.lower() in deriv.lower():
            add(deriv, "derivative", f"衍生物 · {deriv}")
        if code and q.lower() in str(code).lower():
            add(str(code), "sample_code", f"样本编号 · {code}")

    dstmt = select(DcslimsSequencingRun)
    dstmt = filter_stmt_by_projects(dstmt, DcslimsSequencingRun, allowed_ids)
    dstmt = dstmt.where(
        or_(
            DcslimsSequencingRun.sample_name.ilike(f"%{q}%"),
            DcslimsSequencingRun.production_sample_id.ilike(f"%{q}%"),
        )
    )
    r = await db.execute(dstmt.limit(limit * 2))
    for row in r.scalars().all():
        sname, prod = row.sample_name, row.production_sample_id
        if sname and q.lower() in sname.lower():
            add(sname, "dcs_name", f"测序样品 · {sname}")
        if prod and q.lower() in str(prod).lower():
            add(str(prod), "production_id", f"生产编号 · {prod}")

    return out[:limit]
