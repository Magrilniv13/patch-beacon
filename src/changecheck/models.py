from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ChangedFile:
    path: str
    status: str
    additions: int | None = 0
    deletions: int | None = 0
    added_lines: set[int] = field(default_factory=set)
    binary: bool = False
    detail_note: str | None = None


@dataclass
class JUnitSummary:
    reports: list[Path]
    total: int
    failures: int
    errors: int
    skipped: int

    @property
    def passed(self) -> int:
        return max(0, self.total - self.failures - self.errors - self.skipped)


@dataclass
class CoverageReport:
    path: Path
    files: dict[str, dict[int, int]]


@dataclass
class CoverageMatch:
    observed_added_lines: int
    covered_added_lines: int
    added_lines: int
    ambiguous: bool = False
