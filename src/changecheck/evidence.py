from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath

from .errors import ChangeCheckError
from .models import ChangedFile, CoverageMatch, CoverageReport, JUnitSummary


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_junit(paths: list[Path]) -> JUnitSummary | None:
    if not paths:
        return None

    total = failures = errors = skipped = 0

    for path in paths:
        if not path.is_file():
            raise ChangeCheckError(f"JUnit report not found: {path}")
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError) as exc:
            raise ChangeCheckError(f"Could not read JUnit XML at {path}: {exc}") from exc

        cases = [element for element in root.iter() if _local_name(element.tag) == "testcase"]
        if cases:
            for case in cases:
                total += 1
                children = {_local_name(child.tag) for child in case}
                failures += int("failure" in children)
                errors += int("error" in children)
                skipped += int("skipped" in children)
        else:
            total += int(root.attrib.get("tests", "0"))
            failures += int(root.attrib.get("failures", "0"))
            errors += int(root.attrib.get("errors", "0"))
            skipped += int(root.attrib.get("skipped", "0"))

    return JUnitSummary(paths, total, failures, errors, skipped)


def _normalize(path: str) -> str:
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return str(PurePosixPath(normalized))


def parse_coverage(path: Path | None) -> CoverageReport | None:
    if path is None:
        return None
    if not path.is_file():
        raise ChangeCheckError(f"Coverage report not found: {path}")

    if path.suffix.lower() in {".info", ".lcov"}:
        return _parse_lcov(path)

    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise ChangeCheckError(f"Could not read coverage XML at {path}: {exc}") from exc

    files: dict[str, dict[int, int]] = {}
    for element in root.iter():
        if _local_name(element.tag) != "class":
            continue
        filename = element.attrib.get("filename")
        if not filename:
            continue
        normalized = _normalize(filename)
        lines = files.setdefault(normalized, {})
        for child in element.iter():
            if _local_name(child.tag) != "line":
                continue
            try:
                number = int(child.attrib["number"])
                hits = int(child.attrib.get("hits", "0"))
            except (KeyError, ValueError):
                continue
            lines[number] = max(lines.get(number, 0), hits)

    return CoverageReport(path, files)


def match_coverage(change: ChangedFile, coverage: CoverageReport) -> CoverageMatch | None:
    target = _normalize(change.path)
    exact = [name for name in coverage.files if name == target]
    candidates = exact or [
        name
        for name in coverage.files
        if name.endswith("/" + target) or target.endswith("/" + name)
    ]

    if len(candidates) > 1:
        return CoverageMatch(0, 0, len(change.added_lines), ambiguous=True)
    if not candidates:
        return None

    line_hits = coverage.files[candidates[0]]
    observed = change.added_lines.intersection(line_hits)
    covered = {line for line in observed if line_hits[line] > 0}
    return CoverageMatch(
        observed_added_lines=len(observed),
        covered_added_lines=len(covered),
        added_lines=len(change.added_lines),
    )


def _parse_lcov(path: Path) -> CoverageReport:
    files: dict[str, dict[int, int]] = {}
    current: dict[int, int] | None = None

    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ChangeCheckError(f"Could not read LCOV report at {path}: {exc}") from exc

    for record in content.splitlines():
        if record.startswith("SF:"):
            name = _normalize(record[3:].strip())
            current = files.setdefault(name, {})
        elif record.startswith("DA:") and current is not None:
            values = record[3:].split(",")
            if len(values) < 2:
                continue
            try:
                line_number = int(values[0])
                hits = int(values[1])
            except ValueError:
                continue
            current[line_number] = max(current.get(line_number, 0), hits)

    return CoverageReport(path, files)
