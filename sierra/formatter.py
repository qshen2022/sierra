"""Format discovered workflows as Mermaid diagrams and markdown."""

from __future__ import annotations

import re
from pathlib import Path

from .schemas import DiscoveryResult, Workflow
from .validator import CitationStatus


def _escape_mermaid(text: str) -> str:
    """Escape special characters for Mermaid node labels."""
    text = text.replace('"', "'")
    text = text.replace("{", "")
    text = text.replace("}", "")
    text = re.sub(r'[\[\](){}|<>]', '_', text)
    return text


def _make_node_id(text: str) -> str:
    """Create a valid Mermaid node ID from text."""
    return re.sub(r'[^a-zA-Z0-9_]', '_', text).strip('_')[:40]


def workflow_to_mermaid(workflow: Workflow) -> str:
    """Convert a single workflow to a Mermaid flowchart.

    Uses stadium shape ([text]) for decisions to avoid curly braces
    which break VS Code markdown preview.
    """
    lines: list[str] = ["```mermaid", "flowchart TD"]

    if not workflow.steps:
        lines.append(f'    start["{_escape_mermaid(workflow.name)}"]')
        lines.append("```")
        return "\n".join(lines)

    # Add step nodes as rectangles
    for i, step in enumerate(workflow.steps):
        node_id = f"s{i}"
        label = _escape_mermaid(step.name)
        lines.append(f'    s{i}["{label}"]')

    # Connect steps sequentially
    for i in range(len(workflow.steps) - 1):
        lines.append(f"    s{i} --> s{i + 1}")

    # Add decision points as stadium shapes (no curly braces)
    for i, dp in enumerate(workflow.decision_points):
        dp_id = f"d{i}"
        label = _escape_mermaid(dp.condition)
        # Stadium shape: ([ ... ]) — visually distinct, no curly braces
        lines.append(f'    {dp_id}(["{label}"])')
        for j, branch in enumerate(dp.branches):
            br_id = f"d{i}b{j}"
            br_label = _escape_mermaid(branch)
            lines.append(f'    {dp_id} --> {br_id}["{br_label}"]')

    lines.append("```")
    return "\n".join(lines)


def format_workflow_section(
    workflow: Workflow,
    validation: list[CitationStatus] | None = None,
) -> str:
    """Format a single workflow as a markdown section."""
    parts: list[str] = []

    # Header
    confidence_pct = f"{workflow.confidence * 100:.0f}%"
    parts.append(f"### {workflow.name} (confidence: {confidence_pct})")
    parts.append("")
    parts.append(workflow.description)
    parts.append("")

    # Validation summary
    if validation:
        verified = sum(1 for v in validation if v.status == "verified")
        total = len(validation)
        if verified == total:
            parts.append(f"> All {total} source citations verified.")
        else:
            unverified = sum(1 for v in validation if v.status == "unverified")
            partial = sum(1 for v in validation if v.status == "partially_verified")
            parts.append(
                f"> Citations: {verified} verified, {partial} partially verified, "
                f"{unverified} unverified out of {total}"
            )
        parts.append("")

    # Mermaid diagram
    parts.append(workflow_to_mermaid(workflow))
    parts.append("")

    # Steps table
    parts.append("**Steps:**")
    parts.append("")
    parts.append("| # | Step | File | Line | Description |")
    parts.append("|---|------|------|------|-------------|")
    for i, step in enumerate(workflow.steps, 1):
        parts.append(
            f"| {i} | {step.name} | `{step.file}` | {step.line} | {step.description} |"
        )
    parts.append("")

    # Decision points
    if workflow.decision_points:
        parts.append("**Decision Points:**")
        parts.append("")
        for dp in workflow.decision_points:
            branches = ", ".join(dp.branches)
            parts.append(f"- `{dp.condition}` at `{dp.file}:{dp.line}` → {branches}")
        parts.append("")

    # Entry point
    parts.append(
        f"**Entry point:** `{workflow.entry_point.file}:{workflow.entry_point.line}`"
    )
    parts.append("")

    return "\n".join(parts)


def format_discovery_output(
    result: DiscoveryResult,
    validation_results: dict[str, list[CitationStatus]] | None = None,
) -> str:
    """Format the full discovery result as a markdown document."""
    parts: list[str] = []

    parts.append("# Workflow Discovery Report")
    parts.append("")
    parts.append(f"**Workflows found:** {len(result.workflows)}")
    parts.append("")

    if not result.workflows:
        parts.append(
            "No business workflows detected. This may mean the codebase doesn't "
            "contain multi-step business processes, or the workflows are structured "
            "in ways the tool doesn't yet recognize."
        )
        return "\n".join(parts)

    parts.append("---")
    parts.append("")

    for workflow in sorted(result.workflows, key=lambda w: -w.confidence):
        validation = (
            validation_results.get(workflow.name) if validation_results else None
        )
        parts.append(format_workflow_section(workflow, validation))
        parts.append("---")
        parts.append("")

    return "\n".join(parts)


def write_output(content: str, output_dir: str) -> Path:
    """Write the workflow map to disk."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    output_file = out / "workflow_map.md"
    output_file.write_text(content)
    return output_file
