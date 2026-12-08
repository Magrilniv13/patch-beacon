from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .errors import ChangeCheckError
from .evidence import parse_coverage, parse_junit
from .git import collect_changes, discover_repository
from .report import build_report

try:
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations
except ImportError:
    MCPServer = None
    ToolAnnotations = None


def _repo_artifact(repository: Path, supplied: str) -> Path:
    candidate = Path(supplied)
    if candidate.is_absolute():
        raise ChangeCheckError("MCP artifact paths must be relative to the configured repository.")

    try:
        resolved = (repository / candidate).resolve(strict=True)
    except OSError as exc:
        raise ChangeCheckError(f"Could not resolve artifact path {supplied!r}: {exc}") from exc

    if not resolved.is_relative_to(repository):
        raise ChangeCheckError("Artifact paths must stay inside the configured repository.")
    if not resolved.is_file():
        raise ChangeCheckError(f"Artifact path is not a file: {supplied}")
    return resolved


def main(argv: list[str] | None = None) -> int:
    if MCPServer is None or ToolAnnotations is None:
        print(
            "MCP support requires Python 3.11 or newer and the optional dependency. "
            "Install with: python -m pip install 'changecheck[agent]'",
            file=sys.stderr,
        )
        return 2

    parser = argparse.ArgumentParser(
        prog="changecheck-mcp",
        description="Start a read-only MCP server scoped to one Git repository.",
    )
    parser.add_argument("repository", type=Path, help="Git repository the server may inspect")
    args = parser.parse_args(argv)

    try:
        repository = discover_repository(args.repository.expanduser().resolve())
    except ChangeCheckError as exc:
        print(f"changecheck-mcp: {exc}", file=sys.stderr)
        return 2

    server = MCPServer(
        "change-check",
        version=__version__,
        instructions=(
            "You are connected to Change Check, a read-only local repository helper. "
            "Use inspect_worktree to see changed paths and Git line counts. Use "
            "build_preflight_report to summarize supplied JUnit and coverage evidence. "
            "Never claim that tests passed when no JUnit report was supplied. "
            "Do not infer overall correctness or readiness from a score. "
            "This server does not run tests, modify files, make network calls, commit, "
            "push, approve, or comment on changes."
        ),
    )
    annotations = ToolAnnotations(read_only_hint=True, open_world_hint=False)

    @server.tool(annotations=annotations)
    def inspect_worktree(base: str = "") -> str:
        """Inspect changed paths and Git line counts in the configured repository."""
        try:
            changes, basis = collect_changes(repository, base or None)
            result = {
                "repository": repository.name,
                "comparison": basis,
                "changed_files": [
                    {
                        "path": change.path,
                        "state": change.status,
                        "additions": change.additions,
                        "deletions": change.deletions,
                        "added_line_count": len(change.added_lines),
                        "binary": change.binary,
                        "note": change.detail_note,
                    }
                    for change in changes
                ],
                "tests_executed": False,
                "repository_modified": False,
            }
            return json.dumps(result, indent=2)
        except ChangeCheckError as exc:
            return json.dumps({"error": str(exc)})

    @server.tool(annotations=annotations)
    def build_preflight_report(
        base: str = "",
        junit_report: str = "",
        coverage_report: str = "",
    ) -> str:
        """Build an evidence-based Markdown report without writing to the repository."""
        try:
            changes, basis = collect_changes(repository, base or None)
            junit_path = _repo_artifact(repository, junit_report) if junit_report else None
            coverage_path = _repo_artifact(repository, coverage_report) if coverage_report else None
            junit = parse_junit([junit_path] if junit_path else [])
            coverage = parse_coverage(coverage_path)
            return build_report(repository.name, basis, changes, junit, coverage)
        except ChangeCheckError as exc:
            return f"Change Check could not build the report: {exc}"

    server.run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
