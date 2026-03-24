"""Tests for the Mermaid formatter."""

from sierra.formatter import format_discovery_output, workflow_to_mermaid
from sierra.schemas import (
    DecisionPoint,
    DiscoveryResult,
    SourceLocation,
    Workflow,
    WorkflowStep,
)


def _make_workflow() -> Workflow:
    return Workflow(
        name="Order Processing",
        description="Handles order lifecycle",
        confidence=0.85,
        entry_point=SourceLocation(file="orders/service.py", line=10),
        steps=[
            WorkflowStep(
                name="Create Order",
                file="orders/service.py",
                line=12,
                description="Creates a new order",
            ),
            WorkflowStep(
                name="Process Payment",
                file="payments/charge.py",
                line=5,
                description="Charges the customer",
            ),
            WorkflowStep(
                name="Ship Order",
                file="shipping/service.py",
                line=20,
                description="Initiates shipping",
            ),
        ],
        decision_points=[
            DecisionPoint(
                condition="order.total > 500",
                file="orders/service.py",
                line=15,
                branches=["require_approval", "auto_approve"],
            )
        ],
    )


def test_mermaid_generates_valid_output():
    wf = _make_workflow()
    mermaid = workflow_to_mermaid(wf)
    assert "```mermaid" in mermaid
    assert "flowchart TD" in mermaid
    assert "Create Order" in mermaid
    assert "Process Payment" in mermaid
    assert "-->" in mermaid


def test_mermaid_no_curly_braces():
    """Mermaid output must not contain { or } — they break VS Code preview."""
    wf = _make_workflow()
    mermaid = workflow_to_mermaid(wf)
    # Strip the code fences, check the body
    body = mermaid.split("```mermaid")[1].split("```")[0]
    assert "{" not in body
    assert "}" not in body


def test_mermaid_decision_uses_stadium_shape():
    wf = _make_workflow()
    mermaid = workflow_to_mermaid(wf)
    # Decision nodes use ([ ... ]) stadium shape
    assert '(["' in mermaid


def test_format_empty_discovery():
    result = DiscoveryResult(workflows=[])
    output = format_discovery_output(result)
    assert "No business workflows detected" in output


def test_format_discovery_with_workflows():
    result = DiscoveryResult(workflows=[_make_workflow()])
    output = format_discovery_output(result)
    assert "Order Processing" in output
    assert "85%" in output
    assert "orders/service.py" in output
    assert "```mermaid" in output
