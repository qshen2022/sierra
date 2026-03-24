"""Tests for the citation validator."""

import pytest

from sierra.schemas import DecisionPoint, SourceLocation, Workflow, WorkflowStep
from sierra.validator import validate_citations


@pytest.fixture
def sample_repo(tmp_path):
    """Create a repo with known files for validation."""
    (tmp_path / "service.py").write_text(
        "class OrderService:\n"
        "    def create(self):\n"
        "        pass\n"
        "    def process(self):\n"
        "        pass\n"
    )
    (tmp_path / "empty.py").write_text("\n# just a comment\n")
    return tmp_path


def _make_workflow(steps_files: list[tuple[str, int]]) -> Workflow:
    return Workflow(
        name="Test Workflow",
        description="A test",
        confidence=0.9,
        entry_point=SourceLocation(file=steps_files[0][0], line=steps_files[0][1]),
        steps=[
            WorkflowStep(name=f"Step {i}", file=f, line=l, description="desc")
            for i, (f, l) in enumerate(steps_files)
        ],
        decision_points=[],
    )


def test_verified_citation(sample_repo):
    wf = _make_workflow([("service.py", 2)])
    results = validate_citations([wf], str(sample_repo))
    statuses = results["Test Workflow"]
    # Entry point + 1 step = 2 citations, both pointing to same file:line
    assert all(s.status == "verified" for s in statuses)


def test_unverified_file_not_found(sample_repo):
    wf = _make_workflow([("nonexistent.py", 1)])
    results = validate_citations([wf], str(sample_repo))
    statuses = results["Test Workflow"]
    assert all(s.status == "unverified" for s in statuses)


def test_partially_verified_line_out_of_range(sample_repo):
    wf = _make_workflow([("service.py", 999)])
    results = validate_citations([wf], str(sample_repo))
    statuses = results["Test Workflow"]
    assert any(s.status == "partially_verified" for s in statuses)


def test_partially_verified_comment_line(sample_repo):
    wf = _make_workflow([("empty.py", 2)])  # line 2 is "# just a comment"
    results = validate_citations([wf], str(sample_repo))
    statuses = results["Test Workflow"]
    assert any(s.status == "partially_verified" for s in statuses)
