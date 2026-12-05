from starlette.types import ASGIApp, Message, Receive, Scope, Send

SECURITY_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (
        b"permissions-policy",
        b"camera=(), microphone=(), geolocation=()",
    ),
)

SECURITY_HEADER_NAMES = frozenset(
    name for name, _ in SECURITY_HEADERS
)


class SecurityHeadersMiddleware:
    """Add security-related HTTP response headers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:

        # Apply headers only to HTTP responses.
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_security_headers(
            message: Message,
        ) -> None:

            if message["type"] == "http.response.start":
                existing_headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() not in SECURITY_HEADER_NAMES
                ]

                updated_headers = [
                    *existing_headers,
                    *SECURITY_HEADERS,
                ]

                message = {
                    **message,
                    "headers": updated_headers,
                }

            await send(message)

        await self.app(
            scope,
            receive,
            send_with_security_headers,
        )
