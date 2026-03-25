"""Citation validator: check that file:line references exist in the repo."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .schemas import Workflow


@dataclass
class CitationStatus:
    file: str
    line: int
    status: str  # "verified", "partially_verified", "unverified"
    detail: str


def validate_citations(
    workflows: list[Workflow],
    repo_path: str,
) -> dict[str, list[CitationStatus]]:
    """Validate all file:line citations in discovered workflows.

    Returns a dict mapping workflow name -> list of citation statuses.
    """
    root = Path(repo_path).resolve()
    results: dict[str, list[CitationStatus]] = {}

    for wf in workflows:
        statuses: list[CitationStatus] = []

        # Collect all citations from this workflow
        citations: list[tuple[str, int]] = []
        citations.append((wf.entry_point.file, wf.entry_point.line))
        for step in wf.steps:
            citations.append((step.file, step.line))
        for dp in wf.decision_points:
            citations.append((dp.file, dp.line))

        for file_path, line_num in citations:
            status = _check_citation(root, file_path, line_num)
            statuses.append(status)

        results[wf.name] = statuses

    return results


def _check_citation(root: Path, file_path: str, line_num: int) -> CitationStatus:
    """Check if a single file:line citation is valid."""
    full_path = (root / file_path).resolve()

    # Prevent path traversal — reject paths that escape repo root
    if not str(full_path).startswith(str(root.resolve())):
        return CitationStatus(
            file=file_path,
            line=line_num,
            status="unverified",
            detail=f"Path traversal detected: {file_path}",
        )

    if not full_path.exists():
        return CitationStatus(
            file=file_path,
            line=line_num,
            status="unverified",
            detail=f"File not found: {file_path}",
        )

    try:
        lines = full_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except (PermissionError, OSError) as e:
        return CitationStatus(
            file=file_path,
            line=line_num,
            status="unverified",
            detail=f"Cannot read file: {e}",
        )

    if line_num < 1 or line_num > len(lines):
        return CitationStatus(
            file=file_path,
            line=line_num,
            status="partially_verified",
            detail=f"File exists but line {line_num} is out of range (file has {len(lines)} lines)",
        )

    line_content = lines[line_num - 1].strip()
    if not line_content or line_content.startswith("#") or line_content.startswith("//"):
        return CitationStatus(
            file=file_path,
            line=line_num,
            status="partially_verified",
            detail=f"Line {line_num} is a comment or blank",
        )

    return CitationStatus(
        file=file_path,
        line=line_num,
        status="verified",
        detail=f"Verified: {file_path}:{line_num}",
    )


def summarize_validation(
    results: dict[str, list[CitationStatus]],
) -> dict[str, dict[str, int]]:
    """Summarize validation results per workflow."""
    summary: dict[str, dict[str, int]] = {}
    for wf_name, statuses in results.items():
        counts = {"verified": 0, "partially_verified": 0, "unverified": 0}
        for s in statuses:
            counts[s.status] += 1
        summary[wf_name] = counts
    return summary
