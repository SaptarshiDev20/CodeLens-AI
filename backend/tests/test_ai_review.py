import json
from types import SimpleNamespace

import pytest

from app.services import ai_review
from app.schemas.review import AIReviewResult


# --------------------------------------------------
# Helper: Create a valid AI response
# --------------------------------------------------

def create_valid_ai_response():
    result = AIReviewResult(
        overall_assessment="good",
        summary="The code is clear and readable.",
        strengths=[
            "Good use of Python functions.",
            "Readable implementation.",
        ],
        findings=[],
    )

    return result.model_dump_json()


# --------------------------------------------------
# Helper: Mock the Gemini client
# --------------------------------------------------

def install_fake_client(monkeypatch, response_text=None, error=None):

    calls = {}

    class FakeModels:

        def generate_content(self, **kwargs):
            calls["request"] = kwargs

            if error is not None:
                raise error

            return SimpleNamespace(text=response_text)

    class FakeClient:

        def __init__(self, *, api_key, http_options):
            calls["api_key"] = api_key
            calls["http_options"] = http_options
            self.models = FakeModels()

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            calls["client_closed"] = True
            return False

    monkeypatch.setattr(
        ai_review.genai,
        "Client",
        FakeClient,
    )

    return calls


def configure_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-api-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")


# --------------------------------------------------
# 1. Missing API key
# --------------------------------------------------

def test_missing_api_key(monkeypatch):

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_MODEL", "test-model")

    with pytest.raises(ai_review.AIReviewNotConfigured):
        ai_review.review_code_with_ai(
            code="print('Hello')",
            filename="example.py",
            static_findings=[],
        )


# --------------------------------------------------
# 2. Missing model configuration
# --------------------------------------------------

def test_missing_gemini_model(monkeypatch):

    monkeypatch.setenv("GEMINI_API_KEY", "test-api-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    with pytest.raises(ai_review.AIReviewNotConfigured):
        ai_review.review_code_with_ai(
            code="print('Hello')",
            filename="example.py",
            static_findings=[],
        )


# --------------------------------------------------
# 3. Successful AI review
# --------------------------------------------------

def test_successful_ai_review(monkeypatch):

    configure_gemini(monkeypatch)

    calls = install_fake_client(
        monkeypatch,
        response_text=create_valid_ai_response(),
    )

    result = ai_review.review_code_with_ai(
        code="print('Hello')",
        filename="example.py",
        static_findings=[],
    )

    assert isinstance(result, AIReviewResult)
    assert result.overall_assessment == "good"
    assert result.summary == "The code is clear and readable."

    assert calls["api_key"] == "test-api-key"
    assert calls["request"]["model"] == "test-model"

    request_data = json.loads(calls["request"]["contents"])

    assert request_data["filename"] == "example.py"
    assert request_data["source_code"] == "print('Hello')"

    assert calls["client_closed"] is True


# --------------------------------------------------
# 4. Gemini API error
# --------------------------------------------------

def test_gemini_api_error(monkeypatch):

    configure_gemini(monkeypatch)

    class FakeAPIError(Exception):

        def __init__(self, code, message):
            self.code = code
            self.message = message
            super().__init__(message)

    monkeypatch.setattr(
        ai_review.errors,
        "APIError",
        FakeAPIError,
    )

    install_fake_client(
        monkeypatch,
        error=FakeAPIError(503, "Service unavailable"),
    )

    with pytest.raises(
        ai_review.AIReviewServiceError,
        match="Gemini API error",
    ):
        ai_review.review_code_with_ai(
            code="print('Hello')",
            filename="example.py",
            static_findings=[],
        )


# --------------------------------------------------
# 5. Unexpected Gemini request error
# --------------------------------------------------

def test_unexpected_gemini_error(monkeypatch):

    configure_gemini(monkeypatch)

    install_fake_client(
        monkeypatch,
        error=RuntimeError("Connection failed"),
    )

    with pytest.raises(
        ai_review.AIReviewServiceError,
        match="Gemini request failed",
    ):
        ai_review.review_code_with_ai(
            code="print('Hello')",
            filename="example.py",
            static_findings=[],
        )


# --------------------------------------------------
# 6. Empty Gemini response
# --------------------------------------------------

def test_empty_gemini_response(monkeypatch):

    configure_gemini(monkeypatch)

    install_fake_client(
        monkeypatch,
        response_text="",
    )

    with pytest.raises(
        ai_review.AIReviewServiceError,
        match="empty response",
    ):
        ai_review.review_code_with_ai(
            code="print('Hello')",
            filename="example.py",
            static_findings=[],
        )


# --------------------------------------------------
# 7. Invalid Gemini response
# --------------------------------------------------

@pytest.mark.parametrize(
    "response_text",
    [
        "This is not valid JSON",
        "{}",
    ],
)
def test_invalid_gemini_response(monkeypatch, response_text):

    configure_gemini(monkeypatch)

    install_fake_client(
        monkeypatch,
        response_text=response_text,
    )

    with pytest.raises(
        ai_review.AIReviewServiceError,
        match="invalid review structure",
    ):
        ai_review.review_code_with_ai(
            code="print('Hello')",
            filename="example.py",
            static_findings=[],
        )

def test_gemini_client_initialization_failure(monkeypatch):

    configure_gemini(monkeypatch)

    def fail_client(**kwargs):
        raise RuntimeError("Client initialization failed")

    monkeypatch.setattr(
        ai_review.genai,
        "Client",
        fail_client,
    )

    with pytest.raises(
        ai_review.AIReviewServiceError,
        match="Gemini request failed",
    ):
        ai_review.review_code_with_ai(
            code="print('Hello')",
            filename="example.py",
            static_findings=[],
        )

