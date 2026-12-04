from uuid import uuid4

from fastapi import APIRouter, HTTPException

from app.schemas.review import (
    ReviewRequest,
    ReviewSubmissionResponse,
    SeveritySummary
)

from app.services.static_analyzer import analyze_python_code


router = APIRouter(
    prefix="/reviews",
    tags=["Code Reviews"]
)


@router.post(
    "",
    response_model=ReviewSubmissionResponse,
    summary="Submit source code for review"
)
def submit_code_for_review(
    request: ReviewRequest
):

    try:

        findings = analyze_python_code(request.code)

    except RuntimeError as error:

        raise HTTPException(
            status_code=503,
            detail=str(error)
        ) from error

    # Check whether Python syntax validation failed.

    syntax_error = any(
        finding.tool == "AST"
        and finding.rule_id == "SYNTAX_ERROR"
        for finding in findings
    )

    # Identify which analysis tools actually ran.

    if syntax_error:

        tools_used = ["AST"]

        message = (
            "Python syntax validation failed. "
            "Ruff and Bandit analysis were skipped."
        )

    else:

        tools_used = ["AST", "Ruff", "Bandit"]

        message = (
            "Static code analysis completed successfully."
        )

    # Calculate issue counts by severity.

    severity_summary = SeveritySummary(

        high=sum(
            finding.severity == "HIGH"
            for finding in findings
        ),

        medium=sum(
            finding.severity == "MEDIUM"
            for finding in findings
        ),

        low=sum(
            finding.severity == "LOW"
            for finding in findings
        )
    )

    # Build the final API response.

    return ReviewSubmissionResponse(

        review_id=uuid4(),

        status="completed",

        message=message,

        language=request.language,

        filename=request.filename,

        code_length=len(request.code),

        total_issues=len(findings),

        severity_summary=severity_summary,

        tools_used=tools_used,

        findings=findings
    )

