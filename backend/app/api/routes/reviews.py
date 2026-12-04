import logging

from uuid import uuid4

from fastapi import APIRouter, HTTPException

from app.schemas.review import (
    ReviewRequest,
    ReviewSubmissionResponse,
    SeveritySummary
)

from app.services.static_analyzer import analyze_python_code

from app.services.ai_review import (
    review_code_with_ai,
    AIReviewNotConfigured,
    AIReviewServiceError
)


logger = logging.getLogger(__name__)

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

    # 1. Run static analysis.

    try:

        findings = analyze_python_code(
            request.code
        )

    except RuntimeError as error:

        raise HTTPException(
            status_code=503,
            detail=str(error)
        ) from error

    # 2. Check for syntax errors.

    syntax_error = any(
        finding.tool == "AST"
        and finding.rule_id == "SYNTAX_ERROR"
        for finding in findings
    )

    if syntax_error:

        tools_used = ["AST"]

        message = (
            "Python syntax validation failed. "
            "Ruff and Bandit analysis were skipped."
        )

    else:

        tools_used = [
            "AST",
            "Ruff",
            "Bandit"
        ]

        message = (
            "Static code analysis completed successfully."
        )

    # 3. Calculate severity summary.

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

    # 4. Run AI review.

    ai_review = None

    try:

        if syntax_error:
            raise AIReviewServiceError(
                "AI review skipped because Python syntax is invalid."
            )

        ai_review = review_code_with_ai(
            code=request.code,
            filename=request.filename,
            static_findings=findings
        )

        ai_review_status = "completed"

        ai_review_message = (
            "AI code review completed successfully."
        )

    except AIReviewNotConfigured:

        ai_review_status = "not_configured"

        ai_review_message = (
            "Static analysis completed. "
            "Configure GEMINI_API_KEY and GEMINI_MODEL "
            "to enable AI review."
        )

    except AIReviewServiceError:

        logger.exception(
            "AI review failed for submitted code."
        )

        ai_review_status = "failed"

        ai_review_message = (
            "AI review could not be completed. "
            "Configure GEMINI_API_KEY and GEMINI_MODEL "
            "to enable AI review."
        )

    # 5. Return the combined report.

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

        ai_review_status=ai_review_status,

        ai_review_message=ai_review_message,

        ai_review=ai_review
    )
