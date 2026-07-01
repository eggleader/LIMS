"""CLI: parse Excel templates without running the API."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.importers.registry import detect_import_type, get_parser  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="Parse LIMS Excel import file")
    p.add_argument("file", type=Path)
    p.add_argument("--type", choices=["sample", "nucleic", "extraction", "sequencing"])
    p.add_argument("--limit", type=int, default=3)
    args = p.parse_args()

    import_type = args.type or detect_import_type(args.file)
    result = get_parser(import_type).parse(args.file)
    out = {
        "import_type": result.import_type,
        "detected": import_type,
        "sheet": result.sheet_name,
        "header_row": result.header_row,
        "total_rows": len(result.rows),
        "column_mapping": result.column_mapping,
        "preview": result.rows[: args.limit],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
