"""实验管理 Excel 解析（病原样本实验表格）。"""

from __future__ import annotations

from pathlib import Path

from app.importers.base import BaseImporter, ParseResult
from app.importers.excel_utils import load_sheet_rows

LAB_EXPERIMENT_SHEET = "病原样本实验表格"


class LabExperimentImporter(BaseImporter):
    import_type = "labexp"

    def parse(self, path: Path) -> ParseResult:
        sheet, headers, rows = load_sheet_rows(path, sheet_name=LAB_EXPERIMENT_SHEET, header_row=1)
        return ParseResult(
            import_type=self.import_type,
            sheet_name=sheet,
            header_row=1,
            columns=headers,
            rows=rows,
            column_mapping={h: h for h in headers if h},
            meta={"template": "病原实验管理", "module": "LABEXP"},
        )
