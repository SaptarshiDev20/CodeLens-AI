import asyncio

from app.middleware.security_headers import (
    SECURITY_HEADERS,
    SecurityHeadersMiddleware,
)


async def create_downstream_response(
    _scope,
    _receive,
    send,
):
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [
                (b"content-type", b"application/json"),
                (b"x-frame-options", b"ALLOW"),
            ],
        }
    )

    await send(
        {
            "type": "http.response.body",
            "body": b'{"status":"healthy"}',
        }
    )


def test_security_headers_are_added_to_http_response():
    sent_messages = []

    async def receive():
        return {
            "type": "http.request",
            "body": b"",
            "more_body": False,
        }

    async def send(message):
        sent_messages.append(message)

    middleware = SecurityHeadersMiddleware(
        create_downstream_response
    )

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [],
    }

    asyncio.run(middleware(scope, receive, send))

    response_start = sent_messages[0]
    headers = dict(response_start["headers"])

    assert response_start["status"] == 200

    for name, value in SECURITY_HEADERS:
        assert headers[name] == value

    assert headers[b"content-type"] == b"application/json"

    assert sent_messages[1]["body"] == b'{"status":"healthy"}'


def test_existing_security_headers_are_replaced():
    sent_messages = []

    async def downstream(_scope, _receive, response_sender):
        await response_sender(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    (b"x-frame-options", b"ALLOW"),
                    (b"x-frame-options", b"ALLOW-FROM example.com"),
                ],
            }
        )

        await response_sender(
            {
                "type": "http.response.body",
                "body": b"OK",
            }
        )

    async def receive():
        return {
            "type": "http.request",
            "body": b"",
            "more_body": False,
        }

    async def send(message):
        sent_messages.append(message)

    middleware = SecurityHeadersMiddleware(downstream)

    asyncio.run(
        middleware(
            {
                "type": "http",
                "method": "GET",
                "path": "/",
                "headers": [],
            },
            receive,
            send,
        )
    )

    headers = sent_messages[0]["headers"]

    frame_headers = [
        value
        for name, value in headers
        if name.lower() == b"x-frame-options"
    ]

    assert frame_headers == [b"DENY"]


def test_non_http_requests_bypass_security_header_middleware():
    sent_messages = []

    async def downstream(_scope, _receive, response_sender):
        await response_sender(
            {
                "type": "websocket.accept",
                "subprotocol": None,
                "headers": [],
            }
        )

    async def receive():
        return {"type": "websocket.connect"}

    async def send(message):
        sent_messages.append(message)

    middleware = SecurityHeadersMiddleware(downstream)

    asyncio.run(
        middleware(
            {
                "type": "websocket",
                "path": "/ws",
                "headers": [],
            },
            receive,
            send,
        )
    )

    assert sent_messages == [
        {
            "type": "websocket.accept",
            "subprotocol": None,
            "headers": [],
        }
    ]
