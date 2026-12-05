import asyncio

import pytest
from app.api.routes import reviews as review_routes
from app.api.routes.reviews import (
    analyze_python_code,
    review_code_with_ai,
)
from app.main import app
from app.middleware.request_size_limit import (
    MAX_REQUEST_BODY_SIZE,
    RequestBodyLimitMiddleware,
)
from app.schemas.review import AIReviewResult, AnalysisFinding
from fastapi.testclient import TestClient


class IsolatedReviewClient:
    """Give each existing review test request its own test IP."""

    def __init__(self):
        self.request_number = 0

    def post(self, *args, **kwargs):
        self.request_number += 1

        test_address = (
            f"test-client-{self.request_number}",
            50000,
        )

        with TestClient(app, client=test_address) as test_client:
            return test_client.post(*args, **kwargs)


client = IsolatedReviewClient()


def create_ai_result():
    return AIReviewResult(
        overall_assessment="good",
        summary="The submitted code looks good.",
        strengths=["Clear and readable implementation."],
        findings=[],
    )


def test_valid_code_review(monkeypatch):
    finding = AnalysisFinding(
        tool="Ruff",
        rule_id="F401",
        severity="LOW",
        message="Unused import detected.",
        line=1,
        column=1,
    )

    monkeypatch.setattr(
        review_routes,
        analyze_python_code.__name__,
        lambda code: [finding],
    )

    monkeypatch.setattr(
        review_routes,
        review_code_with_ai.__name__,
        lambda **kwargs: create_ai_result(),
    )

    response = client.post(
        "/api/v1/reviews",
        json={
            "filename": "example.py",
            "code": "import os\nprint('Hello')",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "completed"
    assert data["filename"] == "example.py"
    assert data["total_issues"] == 1
    assert data["severity_summary"]["low"] == 1
    assert data["tools_used"] == ["AST", "Ruff", "Bandit"]
    assert data["ai_review_status"] == "completed"
    assert data["ai_review"]["overall_assessment"] == "good"


def test_empty_code_rejected():
    response = client.post(
        "/api/v1/reviews",
        json={"code": "", "filename": "empty.py"},
    )

    assert response.status_code == 422


def test_whitespace_code_rejected():
    response = client.post(
        "/api/v1/reviews",
        json={"code": "   \n  ", "filename": "empty.py"},
    )

    assert response.status_code == 422


def test_oversized_code_rejected():
    response = client.post(
        "/api/v1/reviews",
        json={
            "filename": "large.py",
            "code": "a" * 50001,
        },
    )

    assert response.status_code == 422


def test_extra_request_field_rejected():
    response = client.post(
        "/api/v1/reviews",
        json={
            "filename": "example.py",
            "code": "print('Hello')",
            "unexpected_field": "not allowed",
        },
    )

    assert response.status_code == 422


def test_ai_not_configured_fallback(monkeypatch):
    monkeypatch.setattr(
        review_routes,
        analyze_python_code.__name__,
        lambda code: [],
    )

    def raise_not_configured(**_kwargs):
        raise review_routes.AIReviewNotConfigured(
            "Gemini API key is missing."
        )

    monkeypatch.setattr(
        review_routes,
        review_code_with_ai.__name__,
        raise_not_configured,
    )

    response = client.post(
        "/api/v1/reviews",
        json={
            "filename": "example.py",
            "code": "print('Hello')",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "completed"
    assert data["ai_review_status"] == "not_configured"
    assert data["ai_review"] is None

    assert "GEMINI_API_KEY" in data["ai_review_message"]
    assert "GEMINI_MODEL" in data["ai_review_message"]


def test_ai_service_failure_fallback(monkeypatch):
    monkeypatch.setattr(
        review_routes,
        analyze_python_code.__name__,
        lambda code: [],
    )

    def raise_ai_error(**_kwargs):
        raise review_routes.AIReviewServiceError(
            "Gemini service unavailable."
        )

    monkeypatch.setattr(
        review_routes,
        review_code_with_ai.__name__,
        raise_ai_error,
    )

    response = client.post(
        "/api/v1/reviews",
        json={
            "filename": "example.py",
            "code": "print('Hello')",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "completed"
    assert data["ai_review_status"] == "failed"
    assert data["ai_review"] is None


def test_syntax_error_skips_ai_review(monkeypatch):
    syntax_finding = AnalysisFinding(
        tool="AST",
        rule_id="SYNTAX_ERROR",
        severity="HIGH",
        message="Invalid syntax.",
        line=1,
        column=10,
    )

    monkeypatch.setattr(
        review_routes,
        analyze_python_code.__name__,
        lambda code: [syntax_finding],
    )

    def unexpected_ai_call(**_kwargs):
        pytest.fail("AI review should not run for invalid syntax.")

    monkeypatch.setattr(
        review_routes,
        review_code_with_ai.__name__,
        unexpected_ai_call,
    )

    response = client.post(
        "/api/v1/reviews",
        json={
            "filename": "invalid.py",
            "code": "def broken(",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["tools_used"] == ["AST"]
    assert data["total_issues"] == 1
    assert data["severity_summary"]["high"] == 1
    assert data["ai_review"] is None
    assert data["ai_review_status"] == "failed"

def test_static_analysis_failure_returns_503(monkeypatch):

    def fail_analysis(_code):
        raise RuntimeError("Static analysis timed out.")

    monkeypatch.setattr(
        review_routes,
        analyze_python_code.__name__,
        fail_analysis,
    )

    response = client.post(
        "/api/v1/reviews",
        json={
            "filename": "example.py",
            "code": "print('Hello')",
        },
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Static analysis timed out."


def test_request_body_over_limit_returns_413():
    response = client.post(
        "/api/v1/reviews",
        content=b"x" * (MAX_REQUEST_BODY_SIZE + 1),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 413

    assert response.json() == {
        "detail": (
            "Request body too large. "
            f"Maximum request size is {MAX_REQUEST_BODY_SIZE} bytes."
        )
    }


def test_streamed_request_body_over_limit_returns_413():
    async def run_test():
        chunks = [
            {
                "type": "http.request",
                "body": b"1234567",
                "more_body": True,
            },
            {
                "type": "http.request",
                "body": b"89012",
                "more_body": False,
            },
        ]

        sent_messages = []

        async def receive():
            return chunks.pop(0)

        async def send(message):
            sent_messages.append(message)

        async def mock_app(_scope, _receive, _send):
            pytest.fail("Oversized request should not reach FastAPI.")

        middleware = RequestBodyLimitMiddleware(
            mock_app,
            max_body_size=10,
        )

        await middleware(
            {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/reviews",
                "headers": [],
            },
            receive,
            send,
        )

        assert sent_messages[0]["status"] == 413

        response_body = sent_messages[1]["body"]

        assert b"Request body too large" in response_body

    asyncio.run(run_test())
