import asyncio
import json

from app.core.exception_handlers import (
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.main import app
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException


def create_request(path="/test"):
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": [],
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
        }
    )


def test_http_exception_handler_preserves_status_and_headers():
    exception = StarletteHTTPException(
        status_code=429,
        detail="Rate limit exceeded.",
        headers={"Retry-After": "15"},
    )

    response = asyncio.run(
        http_exception_handler(create_request(), exception)
    )

    assert response.status_code == 429
    assert response.headers["retry-after"] == "15"
    assert json.loads(response.body) == {
        "detail": "Rate limit exceeded."
    }


def test_validation_handler_returns_safe_error_details():
    exception = RequestValidationError(
        [
            {
                "loc": ("body", "code"),
                "msg": "Field required",
                "type": "missing",
                "input": "sensitive submitted input",
            },
            {
                "input": "another value",
            },
        ]
    )

    response = asyncio.run(
        validation_exception_handler(create_request(), exception)
    )

    payload = json.loads(response.body)

    assert response.status_code == 422
    assert payload["detail"][0] == {
        "loc": ["body", "code"],
        "msg": "Field required",
        "type": "missing",
    }
    assert payload["detail"][1] == {
        "loc": [],
        "msg": "Invalid request.",
        "type": "value_error",
    }
    assert b"sensitive submitted input" not in response.body


def test_unhandled_exception_handler_hides_internal_details(caplog):
    try:
        raise RuntimeError("Sensitive internal database detail.")
    except RuntimeError as exception:
        response = asyncio.run(
            unhandled_exception_handler(
                create_request("/test-error"),
                exception,
            )
        )

    payload = json.loads(response.body)

    assert response.status_code == 500
    assert payload == {"detail": "Internal server error."}
    assert b"Sensitive internal database detail" not in response.body
    assert "Unhandled exception for POST /test-error" in caplog.text


def test_exception_handlers_are_registered():
    assert (
        app.exception_handlers[StarletteHTTPException]
        is http_exception_handler
    )

    assert (
        app.exception_handlers[RequestValidationError]
        is validation_exception_handler
    )

    assert (
        app.exception_handlers[Exception]
        is unhandled_exception_handler
    )
