from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .errors import ChangeCheckError
from .evidence import parse_coverage, parse_junit
from .git import collect_changes, discover_repository
from .report import build_report, write_report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="changecheck",
        description="Create a local Markdown evidence report for Git changes.",
    )
    parser.add_argument(
        "repository",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Git repository path (default: current directory)",
    )
    parser.add_argument(
        "--base",
        metavar="REF",
        help="Compare the working tree with a commit or branch instead of HEAD",
    )
    parser.add_argument(
        "--junit",
        action="append",
        type=Path,
        default=[],
        metavar="FILE",
        help="JUnit XML report to include; repeat to combine reports",
    )
    parser.add_argument(
        "--coverage",
        type=Path,
        metavar="FILE",
        help="Cobertura XML or LCOV coverage report used to inspect added lines",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        metavar="FILE",
        help="Write Markdown to a file instead of standard output",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    try:
        repository = discover_repository(args.repository.expanduser().resolve())
        changes, basis = collect_changes(repository, args.base)
        junit_paths = [path.expanduser().resolve() for path in args.junit]
        coverage_path = args.coverage.expanduser().resolve() if args.coverage else None
        junit = parse_junit(junit_paths)
        coverage = parse_coverage(coverage_path)
        report = build_report(repository.name, basis, changes, junit, coverage)

        if args.output:
            output_path = args.output.expanduser().resolve()
            write_report(output_path, report)
            print(f"Report written to {output_path}")
        else:
            sys.stdout.write(report)
    except (ChangeCheckError, OSError) as exc:
        print(f"changecheck: {exc}", file=sys.stderr)
        return 2

    return 0
