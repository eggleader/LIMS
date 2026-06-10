from __future__ import annotations

from pathlib import Path

from app.importers.base import BaseImporter, ParseResult
from app.importers.excel_utils import load_sheet_rows

SAMPLE_COLUMN_MAP = {
    "客户样本名称": "sample_name",
    "单次序号": "batch_seq",
    "采集时间": "collected_at",
    "体积": "volume",
    "样本容器类型": "container_type",
    "样本容器规格": "container_spec",
    "载液": "preservative",
    "测序类型": "seq_type_planned",
    "样本存储条件": "storage_condition",
    "样本类型": "tissue_type",
    "物种来源": "host_species",
    "采样地区": "region",
    "生境": "habitat",
    "备注": "notes",
    "序号": "row_no",
}


class BgiSampleImporter(BaseImporter):
    import_type = "sample"

    def parse(self, path: Path) -> ParseResult:
        sheet, headers, rows = load_sheet_rows(
            path, sheet_name="送样表格", header_row=4
        )
        return ParseResult(
            import_type=self.import_type,
            sheet_name=sheet,
            header_row=4,
            columns=headers,
            rows=rows,
            column_mapping={k: v for k, v in SAMPLE_COLUMN_MAP.items() if k in headers},
            meta={"template": "华大送样表格-模板"},
        )
