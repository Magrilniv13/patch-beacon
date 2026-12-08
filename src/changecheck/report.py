from __future__ import annotations

import html
from pathlib import Path

from .evidence import match_coverage
from .models import ChangedFile, CoverageReport, JUnitSummary


def _cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def _code(value: str) -> str:
    return f"<code>{html.escape(value)}</code>"


def _line_count(value: int | None) -> str:
    return "unavailable" if value is None else str(value)


def build_report(
    repository_name: str,
    basis: str,
    changes: list[ChangedFile],
    junit: JUnitSummary | None,
    coverage: CoverageReport | None,
) -> str:
    tracked = [change for change in changes if change.status != "untracked"]
    untracked = [change for change in changes if change.status == "untracked"]
    known_tracked = [change for change in tracked if change.additions is not None and change.deletions is not None]
    added = sum(change.additions or 0 for change in known_tracked)
    deleted = sum(change.deletions or 0 for change in known_tracked)
    unknown_line_counts = len(tracked) - len(known_tracked)
    lines = [
        "# Change Check Report",
        "",
        f"- Repository: {_code(repository_name)}",
        f"- Comparison: {_cell(basis)}",
        f"- Changed files: {len(changes)} ({len(tracked)} tracked, {len(untracked)} untracked)",
        f"- Tracked line changes (known counts): +{added} / -{deleted}"
        + (f" ({unknown_line_counts} file(s) excluded: line counts unavailable)" if unknown_line_counts else ""),
        "",
        "## Changed files",
        "",
        "| Path | State | Added | Deleted | Added-line coverage |",
        "| --- | --- | ---: | ---: | --- |",
    ]

    if not changes:
        lines.append("| No changes found | — | 0 | 0 | — |")
    else:
        for change in changes:
            if coverage is None:
                coverage_text = "not assessed (no coverage XML)"
            elif change.binary:
                coverage_text = "not applicable (binary)"
            elif not change.added_lines:
                coverage_text = "no added lines to assess"
            else:
                match = match_coverage(change, coverage)
                if match is None:
                    coverage_text = "file not found in report"
                elif match.ambiguous:
                    coverage_text = "ambiguous file name in report"
                else:
                    coverage_text = (
                        f"{match.covered_added_lines}/{match.observed_added_lines} observed lines covered; "
                        f"{match.observed_added_lines}/{match.added_lines} added lines found"
                    )

            if change.detail_note:
                coverage_text = f"{coverage_text}; {_cell(change.detail_note)}"

            lines.append(
                f"| {_code(_cell(change.path))} | {_cell(change.status)} | "
                f"{_line_count(change.additions)} | {_line_count(change.deletions)} | {coverage_text} |"
            )

    lines.extend(["", "## Test evidence", ""])
    if junit is None:
        lines.append("No JUnit XML was supplied, so this report cannot confirm whether tests ran.")
    else:
        report_names = ", ".join(path.name for path in junit.reports)
        lines.append(
            f"JUnit XML ({_cell(report_names)}): {junit.total} tests, {junit.passed} passed, "
            f"{junit.failures} failures, {junit.errors} errors, {junit.skipped} skipped."
        )

    if coverage is None:
        lines.append("No coverage XML was supplied; changed-line coverage was not assessed.")
    else:
        lines.append(f"Coverage XML: {_code(coverage.path.name)}.")

    lines.extend(["", "## Follow-up", ""])
    follow_up: list[str] = []
    if junit is None:
        follow_up.append("Attach a JUnit report if you want the report to record test results.")
    elif junit.failures or junit.errors:
        follow_up.append(
            f"Review the reported {junit.failures} failure(s) and {junit.errors} error(s) before sharing this change."
        )
    elif junit.skipped:
        follow_up.append(f"Review whether the {junit.skipped} skipped test(s) matter for this change.")

    if coverage is None and any(change.added_lines for change in changes):
        follow_up.append("Provide a coverage XML report to inspect whether added lines were recorded as executed.")
    elif coverage is not None:
        for change in changes:
            if change.added_lines and not change.binary:
                match = match_coverage(change, coverage)
                if match is None:
                    follow_up.append(f"Coverage data did not include {_code(change.path)}.")
                elif not match.ambiguous and match.observed_added_lines < match.added_lines:
                    missing = match.added_lines - match.observed_added_lines
                    follow_up.append(
                        f"{missing} added line(s) in {_code(change.path)} were absent from the coverage report."
                    )

    if not follow_up:
        follow_up.append("No follow-up was identified from the evidence supplied.")

    lines.extend(f"- {item}" for item in follow_up)
    lines.extend(
        [
            "",
            "---",
            "",
            "Change Check reports Git facts and supplied artifacts. It does not execute tests, "
            "decide whether a test is meaningful, or determine whether a change is correct.",
            "",
        ]
    )
    return "\n".join(lines)


def write_report(path: Path, report: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")
