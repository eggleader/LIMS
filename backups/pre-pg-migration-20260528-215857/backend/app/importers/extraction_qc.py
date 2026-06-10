from __future__ import annotations

from pathlib import Path

from app.importers.base import BaseImporter, ParseResult
from app.importers.excel_utils import load_sheet_rows

EXTRACTION_COLUMN_MAP = {
    "衍生物编号": "derivative_code",
    "客户样本名称": "sample_name",
    "样本编号": "sample_code",
    "稀释倍数": "dilution_factor",
    "浓度(ng/μL)": "concentration",
    "体积(μL)": "volume",
    "总量(μg)": "total_ug",
    "RIN/RQN": "rin",
    "28S/18S": "ratio_28s_18s",
    "核酸洗脱液": "elution_buffer",
    "实际使用量:体积(μL)": "used_volume_ul",
    "实际使用量:重量(μg)": "used_weight_ug",
    "结果说明": "result_note",
    "结果判定条件": "result_criteria",
    "提取异常类型": "extraction_error",
    "检测异常类型": "qc_error",
}


class ExtractionQcImporter(BaseImporter):
    import_type = "extraction"

    def parse(self, path: Path) -> ParseResult:
        sheet, headers, rows = load_sheet_rows(path, header_row=1)
        return ParseResult(
            import_type=self.import_type,
            sheet_name=sheet,
            header_row=1,
            columns=headers,
            rows=rows,
            column_mapping={
                k: v for k, v in EXTRACTION_COLUMN_MAP.items() if k in headers
            },
            meta={"template": "SPRT提取质检"},
        )
