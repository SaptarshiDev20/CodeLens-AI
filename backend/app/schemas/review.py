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

