from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator
)


# Supported analysis tools and severity levels

AnalysisTool = Literal["AST", "Ruff", "Bandit"]

Severity = Literal["LOW", "MEDIUM", "HIGH"]


class ReviewRequest(BaseModel):

    model_config = ConfigDict(extra="forbid")

    language: Literal["python"] = "python"

    filename: str = Field(
        default="submitted_code.py",
        min_length=1,
        max_length=255
    )

    code: str = Field(
        min_length=1,
        max_length=50_000
    )

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:

        if not value.strip():
            raise ValueError("Source code cannot be empty.")

        return value


class AnalysisFinding(BaseModel):
    """Represents one issue detected by an analysis tool."""

    tool: AnalysisTool

    rule_id: str

    severity: Severity

    message: str

    line: int | None = None

    column: int | None = None


class SeveritySummary(BaseModel):
    """Contains the number of issues at each severity level."""

    high: int = Field(default=0, ge=0)

    medium: int = Field(default=0, ge=0)

    low: int = Field(default=0, ge=0)


class AIReviewFinding(BaseModel):
    """Represents an issue identified by AI."""

    model_config = ConfigDict(extra="forbid")

    category: Literal[
        "logic",
        "correctness",
        "maintainability",
        "performance",
        "readability"
    ]

    severity: Literal["LOW", "MEDIUM", "HIGH"]

    title: str

    explanation: str

    line: int | None

    suggestion: str

    suggested_code: str | None


class AIReviewResult(BaseModel):
    """Structured AI-generated code review."""

    model_config = ConfigDict(extra="forbid")

    overall_assessment: Literal[
        "good",
        "needs_attention",
        "poor"
    ]

    summary: str

    strengths: list[str]

    findings: list[AIReviewFinding]


class ReviewSubmissionResponse(BaseModel):
    """Defines the complete code review API response."""

    review_id: UUID

    status: Literal["completed"]

    message: str

    language: str

    filename: str

    code_length: int

    total_issues: int

    severity_summary: SeveritySummary

    tools_used: list[AnalysisTool]

    findings: list[AnalysisFinding] = Field(
        default_factory=list
    )

    ai_review_status: Literal[
        "completed",
        "not_configured",
        "failed"
    ]

    ai_review_message: str

    ai_review: AIReviewResult | None = None



