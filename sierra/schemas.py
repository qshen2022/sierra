"""Pydantic models for workflow discovery structured output."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SourceLocation(BaseModel):
    file: str = Field(description="Relative file path from repo root")
    line: int = Field(description="Line number (1-indexed)")


class WorkflowStep(BaseModel):
    name: str = Field(description="Short name for this step")
    file: str = Field(description="Relative file path")
    line: int = Field(description="Line number where this step is implemented")
    description: str = Field(description="What this step does")


class DecisionPoint(BaseModel):
    condition: str = Field(description="The condition being evaluated")
    file: str = Field(description="Relative file path")
    line: int = Field(description="Line number")
    branches: list[str] = Field(description="Possible outcomes/branches")


class Workflow(BaseModel):
    name: str = Field(description="Human-readable workflow name")
    description: str = Field(description="One-paragraph summary of what this workflow does")
    confidence: float = Field(
        ge=0.0, le=1.0,
        description="Confidence score: 0.0-1.0",
    )
    entry_point: SourceLocation = Field(description="Where the workflow starts")
    steps: list[WorkflowStep] = Field(description="Ordered steps in the workflow")
    decision_points: list[DecisionPoint] = Field(
        default_factory=list,
        description="Conditional branches in the workflow",
    )


class DiscoveryResult(BaseModel):
    workflows: list[Workflow] = Field(
        default_factory=list,
        description="All discovered business workflows",
    )
