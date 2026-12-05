import asyncio

from app.middleware.request_size_limit import RequestBodyLimitMiddleware


class DownstreamRecorder:
    def __init__(self):
        self.calls = []

    async def __call__(self, received_scope, _receive, _send):
        self.calls.append(received_scope)

def test_non_target_requests_pass_through():
    scopes = [
        {
            "type": "websocket",
            "method": "POST",
            "path": "/api/v1/reviews",
            "headers": [],
        },
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/reviews",
            "headers": [],
        },
        {
            "type": "http",
            "method": "POST",
            "path": "/other",
            "headers": [],
        },
    ]

    for scope in scopes:
        downstream = DownstreamRecorder()

        async def receive():
            return {"type": "http.disconnect"}

        async def send(_message):
            pass

        middleware = RequestBodyLimitMiddleware(downstream)

        asyncio.run(middleware(scope, receive, send))

        assert downstream.calls == [scope]


def test_invalid_content_length_returns_400():
    sent_messages = []

    async def receive():
        raise AssertionError("Request body should not be read.")

    async def downstream(_scope, _receive, _send):
        raise AssertionError("Request should be rejected.")

    async def send(message):
        sent_messages.append(message)

    middleware = RequestBodyLimitMiddleware(downstream)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/reviews",
        "headers": [(b"content-length", b"invalid")],
    }

    asyncio.run(middleware(scope, receive, send))

    assert sent_messages[0]["status"] == 400
    assert b"Invalid Content-Length header" in sent_messages[1]["body"]


def test_client_disconnect_stops_processing():
    app_called = False
    sent_messages = []

    async def receive():
        return {"type": "http.disconnect"}

    async def downstream(_scope, _receive, _send):
        nonlocal app_called
        app_called = True

    async def send(message):
        sent_messages.append(message)

    middleware = RequestBodyLimitMiddleware(downstream)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/reviews",
        "headers": [],
    }

    asyncio.run(middleware(scope, receive, send))

    assert app_called is False
    assert sent_messages == []



def test_unexpected_message_and_body_replay():
    messages = [
        {"type": "custom.event"},
        {
            "type": "http.request",
            "body": b"print('hello')",
            "more_body": False,
        },
        {"type": "http.disconnect"},
    ]

    received_messages = []

    async def receive():
        return messages.pop(0)

    async def downstream(_scope, downstream_receive, _send):
        first_message = await downstream_receive()
        second_message = await downstream_receive()

        received_messages.extend(
            [first_message, second_message]
        )

    async def send(_message):
        pass

    middleware = RequestBodyLimitMiddleware(
        downstream,
        max_body_size=100,
    )

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/reviews",
        "headers": [],
    }

    asyncio.run(middleware(scope, receive, send))

    assert received_messages[0]["type"] == "http.request"
    assert received_messages[0]["body"] == b"print('hello')"
    assert received_messages[1]["type"] == "http.disconnect"
