"""大批量导入预览：服务端暂存全量行，前端仅展示抽样。"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from app.config import settings

PREVIEW_UI_LIMIT = 100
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
    """行数超过 UI 限制时写入暂存，返回 preview_id。"""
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
    """截断返回给前端的 rows，全量写入暂存。"""
    rows = payload.get("rows") or []
    total = len(rows)
    preview_id = stage_import_preview(payload)
    truncated = preview_id is not None
    display_rows = rows[:PREVIEW_UI_LIMIT] if truncated else rows
    return {
        **{k: v for k, v in payload.items() if k != "rows"},
        "rows": display_rows,
        "total_rows": total,
        "preview_id": preview_id,
        "truncated": truncated,
        "preview_ui_limit": PREVIEW_UI_LIMIT,
    }
