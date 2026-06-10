from __future__ import annotations

from pathlib import Path

from app.importers.base import BaseImporter, ParseResult
from app.importers.excel_utils import load_sheet_rows

SEQUENCING_COLUMN_MAP = {
    "状态": "delivery_status",
    "加测样品编号 ": "retest_sample_id",
    "加测样品编号": "retest_sample_id",
    "生产样品编号": "production_sample_id",
    "样品名称": "sample_name",
    "物种": "species",
    "数据文件名称": "data_file_name",
    "归属方向": "department",
    "任务单号": "task_order_no",
    "下单区域": "order_region",
    "意向生产区域": "intended_region",
    "生产区域": "production_region",
    "SN号": "sn",
    "碱基质量体系": "quality_system",
    "任务单类型": "task_type",
    "任务单下单时间": "ordered_at",
    "交付时间": "delivered_at",
    "芯片备份时间": "chip_backup_at",
    "下单人": "ordered_by_name",
    "项目名称": "project_name",
    "项目编号": "project_code",
    "子项目代码": "subproject_code",
    "子项目名称": "subproject_name",
    "文库类型": "library_type",
    "测序类型": "seq_type",
    "子文库号": "sublibrary_code",
    "Barcode号": "barcode",
    "文库号": "library_code",
    "建库开始日期": "library_start_at",
    "建库结束日期": "library_end_at",
    "DNB号": "dnb_no",
    "芯片号": "chip_id",
    "Lane": "lane",
    "Machine": "machine",
    "测序试剂版本": "reagent_version",
    "上机时间": "run_start_at",
    "下机时间": "run_end_at",
    "测序平台": "platform",
    "SplitRate%": "split_rate",
    "ESR%": "esr",
    "GC%": "gc_percent",
    "ReadNum": "read_num",
    "BaseNum": "base_num",
    "N_Count%": "n_count_percent",
    ">Q30%(total)": "q30_total",
    "Average sequencing depth (X)": "avg_depth",
    "Coverage at least 20X (%)": "coverage_20x",
}


class BgiSequencingImporter(BaseImporter):
    import_type = "sequencing"

    def parse(self, path: Path) -> ParseResult:
        sheet, headers, rows = load_sheet_rows(
            path, sheet_name="测序数据", header_row=1
        )
        return ParseResult(
            import_type=self.import_type,
            sheet_name=sheet,
            header_row=1,
            columns=headers,
            rows=rows,
            column_mapping={
                k: v for k, v in SEQUENCING_COLUMN_MAP.items() if k in headers
            },
            meta={"template": "测序数据"},
        )
