from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ParseResult:
    import_type: str
    sheet_name: str
    header_row: int
    columns: list[str]
    rows: list[dict[str, Any]]
    column_mapping: dict[str, str]  # file_col -> system_field
    meta: dict[str, Any] = field(default_factory=dict)


class BaseImporter(ABC):
    import_type: str

    @abstractmethod
    def parse(self, path: Path) -> ParseResult:
        ...

    def preview(self, path: Path, limit: int = 10) -> ParseResult:
        result = self.parse(path)
        result.rows = result.rows[:limit]
        return result
