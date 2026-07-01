"""导入预览：行分类、入库计划统计、暂存与界面行合并。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def partition_import_rows(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(完全相同行, 需用户处理的行：新增/差异/校验错误)。"""
    identical: list[dict[str, Any]] = []
    actionable: list[dict[str, Any]] = []
    for row in rows:
        if row.get("_dup_status") == "identical":
            identical.append(row)
        else:
            actionable.append(row)
    return identical, actionable


def compute_import_plan(
    rows: list[dict[str, Any]],
    will_import: Callable[[dict[str, Any]], bool],
    *,
    kind_resolver: Callable[[dict[str, Any]], str] | None = None,
) -> dict[str, int]:
    new_n = identical_n = conflict_n = error_n = 0
    will = will_n = will_r = 0
    unresolved = 0
    for row in rows:
        st = row.get("_dup_status", "new")
        if row.get("_errors"):
            error_n += 1
        elif st == "identical":
            identical_n += 1
        elif st == "conflict":
            conflict_n += 1
            if not row.get("_dup_action"):
                unresolved += 1
        else:
            new_n += 1
        if will_import(row):
            will += 1
            if kind_resolver:
                k = kind_resolver(row)
                if k == "nucleic":
                    will_n += 1
                else:
                    will_r += 1
    return {
        "new": new_n,
        "identical": identical_n,
        "conflict": conflict_n,
        "error_rows": error_n,
        "total": len(rows),
        "actionable": new_n + conflict_n + error_n,
        "will_import": will,
        "will_import_nucleic": will_n,
        "will_import_raw": will_r,
        "unresolved_conflict": unresolved,
    }


def merge_staged_with_ui(
    staged_rows: list[dict[str, Any]],
    ui_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """将界面上的勾选/编辑合并回服务端暂存的全量行（按 _row_id）。"""
    ui_by_id: dict[str, Any] = {}
    for row in ui_rows:
        rid = row.get("_row_id")
        if rid:
            ui_by_id[str(rid)] = row
    merged: list[dict[str, Any]] = []
    for row in staged_rows:
        out = dict(row)
        rid = out.get("_row_id")
        if rid and str(rid) in ui_by_id:
            u = ui_by_id[str(rid)]
            for key in ("_selected", "_dup_action", "_dup_status", "_errors", "_dup_diffs"):
                if key in u:
                    out[key] = u[key]
            for key, val in u.items():
                if not str(key).startswith("_"):
                    out[key] = val
        merged.append(out)
    return merged
