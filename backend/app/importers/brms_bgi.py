"""BRMS：华大送样表（核酸/非核酸）统一解析。"""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from app.importers.base import BaseImporter, ParseResult
from app.importers.bgi_meta import parse_bgi_shipping_meta
from app.importers.excel_utils import load_sheet_rows
from app.services.brms_import_util import headers_have_per_row_submitted

# 核酸与非核酸共用列映射（列名一致部分）
BRMS_COLUMN_MAP = {
    "客户样本名称": "sample_name",
    "单次序号": "batch_seq",
    "采集时间": "collection_date",
    "体积": "volume",
    "体积（ul）": "volume",
    "体积(ul)": "volume",
    "体积（μl）": "volume",
    "体积(μl)": "volume",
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
    "浓度(ng/ul)": "concentration",
    "浓度(ng/μL)": "concentration",
    "A280/A260": "a280_a260",
    "A260/A230": "a260_a230",
    "完整性(RIN)": "rin",
}


def detect_brms_kind(path: Path) -> tuple[str, str, int]:
    """返回 (sample_kind, sheet_name, header_row)。"""
    name = path.name
    if "核酸" in name:
        return "nucleic", "核酸送样表格", 4
    wb = load_workbook(path, read_only=True)
    try:
        sheets = wb.sheetnames
        if "核酸送样表格" in sheets:
            return "nucleic", "核酸送样表格", 4
        if "送样表格" in sheets:
            return "raw", "送样表格", 4
    finally:
        wb.close()
    return "raw", "送样表格", 4


class BrmsBgiImporter(BaseImporter):
    import_type = "brms"

    def parse(self, path: Path) -> ParseResult:
        kind, sheet, header_row = detect_brms_kind(path)
        _, headers, rows = load_sheet_rows(path, sheet_name=sheet, header_row=header_row)
        shipping = parse_bgi_shipping_meta(path, sheet)
        mapping = {k: v for k, v in BRMS_COLUMN_MAP.items() if k in headers}
        cols = [h for h in headers if h]
        per_row_submitted = headers_have_per_row_submitted(headers)
        return ParseResult(
            import_type="brms",
            sheet_name=sheet,
            header_row=header_row,
            columns=headers,
            rows=rows,
            column_mapping=mapping,
            meta={
                "module": "BRMS",
                "sample_kind": kind,
                "template": "华大送样表格",
                "template_variant": "per_row_v2" if per_row_submitted else "legacy",
                "per_row_submitted_at": per_row_submitted,
                "per_row_sample_kind": per_row_submitted,
                "column_count": len(cols),
                "columns_detail": [
                    {
                        "index": i + 1,
                        "name": h,
                        "mapped_field": mapping.get(h),
                    }
                    for i, h in enumerate(cols)
                ],
                "shipping_meta": shipping,
            },
        )
