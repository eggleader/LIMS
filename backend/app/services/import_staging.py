"""大批量导入预览：服务端暂存全量行，前端仅展示需处理行。"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from app.config import settings
from app.services.import_preview_plan import partition_import_rows

PREVIEW_UI_LIMIT = 500
_STAGING_DIR = Path(getattr(settings, "import_staging_dir", "/tmp/lims_import_staging"))
_TTL_SEC = 3600 * 6


def _staging_path(preview_id: str) -> Path:
    return _STAGING_DIR / f"{preview_id}.json"


def _cleanup_old() -> None:
    if not _STAGING_DIR.exists():
        return
    cutoff = time.time() - _TTL_SEC
    for p in _STAGING_DIR.glob("*.json"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)
        except OSError:
            pass


def stage_import_preview(payload: dict[str, Any]) -> str | None:
    """全量行写入暂存（超过展示上限或总行数较多时）。"""
    rows = payload.get("rows") or []
    if len(rows) <= PREVIEW_UI_LIMIT:
        return None
    _STAGING_DIR.mkdir(parents=True, exist_ok=True)
    _cleanup_old()
    preview_id = str(uuid.uuid4())
    data = {**payload, "rows": rows, "staged_at": time.time()}
    _staging_path(preview_id).write_text(
        json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8"
    )
    return preview_id


def load_staged_preview(preview_id: str) -> dict[str, Any] | None:
    path = _staging_path(preview_id)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def drop_staged_preview(preview_id: str | None) -> None:
    if not preview_id:
        return
    try:
        _staging_path(preview_id).unlink(missing_ok=True)
    except OSError:
        pass


def package_preview_response(payload: dict[str, Any]) -> dict[str, Any]:
    """完全相同行不进入前端表格；全量仍暂存供提交合并。优先展示差异行。"""
    all_rows = payload.get("rows") or []
    identical, actionable = partition_import_rows(all_rows)
    total = len(all_rows)

    full_payload = {**payload, "rows": all_rows}
    preview_id = stage_import_preview(full_payload)
    truncated = preview_id is not None

    # 差异行优先展示，便于用户先处理；其余（新增等）跟在后面
    conflicts = [r for r in actionable if r.get("_dup_status") == "conflict"]
    others = [r for r in actionable if r.get("_dup_status") != "conflict"]
    ordered_actionable = conflicts + others

    display_rows = ordered_actionable
    if len(ordered_actionable) > PREVIEW_UI_LIMIT:
        display_rows = ordered_actionable[:PREVIEW_UI_LIMIT]

    return {
        **{k: v for k, v in payload.items() if k != "rows"},
        "rows": display_rows,
        "total_rows": total,
        "actionable_row_count": len(actionable),
        "display_row_count": len(display_rows),
        "skipped_identical_preview": len(identical),
        "preview_id": preview_id,
        "truncated": truncated,
        "preview_ui_limit": PREVIEW_UI_LIMIT,
        "display_scope": "actionable_only",
    }
