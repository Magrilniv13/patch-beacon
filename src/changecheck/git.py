from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .errors import ChangeCheckError
from .models import ChangedFile

_MAX_UNTRACKED_BYTES = 5 * 1024 * 1024
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def _run_git(repo: Path, arguments: list[str], *, allow_failure: bool = False) -> str:
    try:
        completed = subprocess.run(
            ["git", *arguments],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:
        raise ChangeCheckError("Git is not installed or is not available on PATH.") from exc

    if completed.returncode != 0 and not allow_failure:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise ChangeCheckError(detail or "Git could not read this repository.")
    return completed.stdout


def discover_repository(path: Path) -> Path:
    try:
        output = _run_git(path, ["rev-parse", "--show-toplevel"])
    except ChangeCheckError as exc:
        raise ChangeCheckError(
            f"{path} is not inside a Git repository. Run Change Check from a repository or pass a repository path."
        ) from exc
    return Path(output.strip()).resolve()


def _diff_arguments(mode: str | None, reference: str | None, options: list[str], path: str | None = None) -> list[str]:
    arguments = ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames", *options]
    if mode == "cached":
        arguments.append("--cached")
    if reference is not None:
        arguments.append(reference)
    arguments.append("--")
    if path is not None:
        arguments.append(path)
    return arguments


def _parse_numstat(output: str) -> dict[str, tuple[int | None, int | None, bool]]:
    result: dict[str, tuple[int | None, int | None, bool]] = {}
    for record in output.split("\0"):
        if not record:
            continue
        parts = record.split("\t", 2)
        if len(parts) != 3:
            continue
        added_text, deleted_text, path = parts
        binary = added_text == "-" or deleted_text == "-"
        added = None if added_text == "-" else int(added_text)
        deleted = None if deleted_text == "-" else int(deleted_text)
        result[path] = (added, deleted, binary)
    return result


def _parse_name_status(output: str) -> dict[str, str]:
    values = output.split("\0")
    result: dict[str, str] = {}
    index = 0
    while index + 1 < len(values):
        status = values[index]
        path = values[index + 1]
        if status and path:
            result[path] = status[:1]
        index += 2
    return result


def _add_optional(left: int | None, right: int | None) -> int | None:
    if left is None or right is None:
        return None
    return left + right


def _parse_added_lines(patch: str) -> set[int]:
    added: set[int] = set()
    new_line: int | None = None

    for line in patch.splitlines():
        match = _HUNK.match(line)
        if match:
            new_line = int(match.group(1))
            continue
        if new_line is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            added.add(new_line)
            new_line += 1
        elif line.startswith(" "):
            new_line += 1
        elif line.startswith("-") or line.startswith("\\"):
            continue

    return added


def _status_label(statuses: set[str]) -> str:
    if "A" in statuses:
        return "added"
    if "D" in statuses:
        return "deleted"
    if "T" in statuses:
        return "type changed"
    if "M" in statuses:
        return "modified"
    return "changed"


def _collect_tracked_changes(repo: Path, mode: str | None, reference: str | None) -> dict[str, ChangedFile]:
    status_output = _run_git(repo, _diff_arguments(mode, reference, ["--name-status", "-z"]))
    numstat_output = _run_git(repo, _diff_arguments(mode, reference, ["--numstat", "-z"]))
    statuses = _parse_name_status(status_output)
    numbers = _parse_numstat(numstat_output)
    paths = sorted(set(statuses) | set(numbers))
    changes: dict[str, ChangedFile] = {}

    for path in paths:
        additions, deletions, binary = numbers.get(path, (0, 0, False))
        change = ChangedFile(
            path=path,
            status=_status_label({statuses.get(path, "M")}),
            additions=additions,
            deletions=deletions,
            binary=binary,
        )
        patch = _run_git(
            repo,
            _diff_arguments(mode, reference, ["--unified=0"], path),
        )
        change.added_lines = _parse_added_lines(patch)
        changes[path] = change
    return changes


def _read_untracked(repo: Path, path: str) -> ChangedFile:
    change = ChangedFile(path=path, status="untracked")
    file_path = repo / path

    if file_path.is_symlink():
        change.detail_note = "Untracked symlink; content was not read."
        return change

    try:
        size = file_path.stat().st_size
        if size > _MAX_UNTRACKED_BYTES:
            change.detail_note = "Untracked file exceeds the 5 MiB local read limit."
            return change
        content = file_path.read_bytes()
    except OSError:
        change.detail_note = "Untracked file could not be read."
        return change

    if b"\0" in content:
        change.binary = True
        change.additions = None
        change.deletions = None
        change.detail_note = "Untracked binary file; line counts are unavailable."
        return change

    text = content.decode("utf-8", errors="replace")
    line_count = len(text.splitlines())
    change.additions = line_count
    change.added_lines = set(range(1, line_count + 1))
    return change


def collect_changes(repo: Path, base: str | None = None) -> tuple[list[ChangedFile], str]:
    if base and base.startswith("-"):
        raise ChangeCheckError("The --base value cannot start with a dash.")

    if base:
        modes: list[str | None] = [None]
        reference: str | None = base
        basis = f"working tree compared with {base}"
    else:
        head = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )
        if head.returncode == 0:
            modes = [None]
            reference = "HEAD"
            basis = "working tree compared with HEAD"
        else:
            modes = ["cached", None]
            reference = None
            basis = "staged and unstaged changes; repository has no commit yet"

    combined: dict[str, ChangedFile] = {}
    for mode in modes:
        current = _collect_tracked_changes(repo, mode, reference)
        for path, incoming in current.items():
            existing = combined.get(path)
            if existing is None:
                combined[path] = incoming
                continue
            existing.additions = _add_optional(existing.additions, incoming.additions)
            existing.deletions = _add_optional(existing.deletions, incoming.deletions)
            existing.binary = existing.binary or incoming.binary
            existing.added_lines.update(incoming.added_lines)
            existing.status = _status_label({existing.status[:1].upper(), incoming.status[:1].upper()})

    untracked_output = _run_git(
        repo,
        ["ls-files", "--others", "--exclude-standard", "-z"],
    )
    for path in filter(None, untracked_output.split("\0")):
        combined[path] = _read_untracked(repo, path)

    return sorted(combined.values(), key=lambda change: change.path.casefold()), basis
