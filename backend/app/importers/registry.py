from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from app.importers.base import BaseImporter
from app.importers.extraction_qc import ExtractionQcImporter
from app.importers.nucleic_bgi import BgiNucleicImporter
from app.importers.sample_bgi import BgiSampleImporter
from app.importers.sequencing_bgi import BgiSequencingImporter

PARSERS: dict[str, BaseImporter] = {
    "sample": BgiSampleImporter(),
    "nucleic": BgiNucleicImporter(),
    "extraction": ExtractionQcImporter(),
    "sequencing": BgiSequencingImporter(),
}


def get_parser(import_type: str) -> BaseImporter:
    if import_type not in PARSERS:
        raise ValueError(f"Unknown import type: {import_type}")
    return PARSERS[import_type]


def detect_import_type(path: Path) -> str:
    name = path.name
    if "核酸" in name:
        return "nucleic"
    if "提取质检" in name or "提取" in name and "质检" in name:
        return "extraction"
    if name.startswith("测序数据") or "测序" in name:
        return "sequencing"
    if "送样" in name:
        return "sample"

    wb = load_workbook(path, read_only=True)
    try:
        sheets = set(wb.sheetnames)
        if "测序数据" in sheets:
            return "sequencing"
        if "核酸送样表格" in sheets:
            return "nucleic"
        if "送样表格" in sheets:
            return "sample"
        first = wb[wb.sheetnames[0]]
        row1 = next(first.iter_rows(max_row=1, values_only=True))
        headers = {str(c).strip() for c in row1 if c}
        if "衍生物编号" in headers and "样本编号" in headers:
            return "extraction"
        if "生产样品编号" in headers and "样品名称" in headers:
            return "sequencing"
    finally:
        wb.close()

    return "sample"
