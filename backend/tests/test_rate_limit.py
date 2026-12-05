import asyncio

import pytest
from app.middleware.rate_limit import InMemoryRateLimitMiddleware


class DownstreamRecorder:
    def __init__(self):
        self.calls = 0

    async def __call__(self, _scope, _receive, _send):
        self.calls += 1


def run_middleware(
    middleware,
    client_ip: str | None = "192.0.2.1",
    method: str = "POST",
    path: str = "/api/v1/reviews",
    scope_type: str = "http",
):
    sent_messages = []

    async def receive():
        return {
            "type": "http.request",
            "body": b"",
            "more_body": False,
        }

    async def send(message):
        sent_messages.append(message)

    scope = {
        "type": scope_type,
        "method": method,
        "path": path,
        "headers": [],
        "client": (
            (client_ip, 50000)
            if client_ip is not None
            else None
        ),
    }

    asyncio.run(middleware(scope, receive, send))

    return sent_messages


def test_rate_limit_returns_429_after_allowed_requests():
    downstream = DownstreamRecorder()

    middleware = InMemoryRateLimitMiddleware(
        downstream,
        max_requests=2,
        window_seconds=60,
    )

    run_middleware(middleware)
    run_middleware(middleware)

    rejected = run_middleware(middleware)

    assert downstream.calls == 2
    assert rejected[0]["status"] == 429

    headers = dict(rejected[0]["headers"])
    assert b"retry-after" in headers
    assert int(headers[b"retry-after"]) >= 1

    assert b"Rate limit exceeded" in rejected[1]["body"]


def test_requests_are_allowed_after_window_expires():
    downstream = DownstreamRecorder()

    middleware = InMemoryRateLimitMiddleware(
        downstream,
        max_requests=1,
        window_seconds=1,
    )

    run_middleware(middleware)

    rejected = run_middleware(middleware)

    assert rejected[0]["status"] == 429

    import time
    time.sleep(1.1)

    allowed = run_middleware(middleware)

    assert allowed == []
    assert downstream.calls == 2


def test_different_clients_have_separate_limits():
    downstream = DownstreamRecorder()

    middleware = InMemoryRateLimitMiddleware(
        downstream,
        max_requests=1,
        window_seconds=60,
    )

    run_middleware(middleware, client_ip="192.0.2.1")
    second_client = run_middleware(
        middleware,
        client_ip="192.0.2.2",
    )

    assert second_client == []
    assert downstream.calls == 2


def test_missing_client_address_uses_unknown_bucket():
    downstream = DownstreamRecorder()

    middleware = InMemoryRateLimitMiddleware(
        downstream,
        max_requests=1,
        window_seconds=60,
    )

    run_middleware(middleware, client_ip=None)
    rejected = run_middleware(middleware, client_ip=None)

    assert downstream.calls == 1
    assert rejected[0]["status"] == 429


def test_non_target_requests_bypass_rate_limiting():
    downstream = DownstreamRecorder()

    middleware = InMemoryRateLimitMiddleware(
        downstream,
        max_requests=1,
        window_seconds=60,
    )

    run_middleware(middleware, scope_type="websocket")
    run_middleware(middleware, method="GET")
    run_middleware(middleware, path="/other")

    assert downstream.calls == 3


def test_client_storage_remains_bounded():
    downstream = DownstreamRecorder()

    middleware = InMemoryRateLimitMiddleware(
        downstream,
        max_requests=1,
        window_seconds=60,
        max_tracked_clients=1,
    )

    run_middleware(middleware, client_ip="192.0.2.1")
    run_middleware(middleware, client_ip="192.0.2.2")
    run_middleware(middleware, client_ip="192.0.2.1")

    assert downstream.calls == 3
    assert len(middleware._requests) == 1


@pytest.mark.parametrize(
    ("configuration", "message"),
    [
        (
            {"max_requests": 0},
            "max_requests must be at least 1.",
        ),
        (
            {"window_seconds": 0},
            "window_seconds must be at least 1.",
        ),
        (
            {"max_tracked_clients": 0},
            "max_tracked_clients must be at least 1.",
        ),
    ],
)
def test_invalid_configuration_is_rejected(configuration, message):
    with pytest.raises(ValueError, match=message):
        InMemoryRateLimitMiddleware(
            DownstreamRecorder(),
            **configuration,
        )
