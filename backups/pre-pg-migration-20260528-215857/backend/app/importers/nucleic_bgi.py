from __future__ import annotations

from pathlib import Path

from app.importers.base import BaseImporter, ParseResult
from app.importers.bgi_meta import parse_bgi_shipping_meta
from app.importers.excel_utils import load_sheet_rows
from app.importers.sample_bgi import SAMPLE_COLUMN_MAP

NUCLEIC_EXTRA_MAP = {
    "浓度(ng/ul)": "concentration",
    "浓度(ng/μL)": "concentration_ng_ul",
    "A280/A260": "a280_a260",
    "A260/A230": "a260_a230",
    "完整性(RIN)": "rin",
}


class BgiNucleicImporter(BaseImporter):
    import_type = "nucleic"

    def parse(self, path: Path) -> ParseResult:
        sheet, headers, rows = load_sheet_rows(
            path, sheet_name="核酸送样表格", header_row=4
        )
        mapping = {**SAMPLE_COLUMN_MAP, **NUCLEIC_EXTRA_MAP}
        shipping = parse_bgi_shipping_meta(path, sheet)
        columns_detail = [
            {
                "index": idx + 1,
                "name": h,
                "mapped_field": mapping.get(h),
                "in_data": h in (rows[0].keys() if rows else []),
            }
            for idx, h in enumerate(headers)
            if h
        ]
        return ParseResult(
            import_type=self.import_type,
            sheet_name=sheet,
            header_row=4,
            columns=headers,
            rows=rows,
            column_mapping={k: v for k, v in mapping.items() if k in headers},
            meta={
                "template": "华大送样表格-模板（核酸）",
                "template_file": path.name,
                "column_count": len([h for h in headers if h]),
                "columns_detail": columns_detail,
                "shipping_meta": shipping,
            },
        )
