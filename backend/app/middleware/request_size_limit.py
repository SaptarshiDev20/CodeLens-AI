from starlette.types import ASGIApp, Receive, Scope, Send

MAX_REQUEST_BODY_SIZE = 1024 * 1024  # 1 MiB


class RequestBodyLimitMiddleware:
    """Reject oversized source-code review request bodies."""

    def __init__(
        self,
        app: ASGIApp,
        max_body_size: int = MAX_REQUEST_BODY_SIZE,
    ) -> None:
        self.app = app
        self.max_body_size = max_body_size

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:

        # Protect the code-review submission endpoint.
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"] != "/api/v1/reviews"
        ):
            await self.app(scope, receive, send)
            return

        # Reject requests that declare an oversized Content-Length.
        # Read the Content-Length header with an explicit type.
        content_length: bytes | None = None

        for header_name, header_value in scope.get("headers", []):
            if header_name.lower() == b"content-length":
                content_length = header_value
                break

        if content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError:
                await self._reject_request(
                    send,
                    status_code=400,
                    detail="Invalid Content-Length header.",
                )
                return

            if declared_length > self.max_body_size:
                await self._reject_request(send)
                return


        # Also enforce the limit when Content-Length is absent.
        body = bytearray()

        while True:
            message = await receive()

            if message["type"] == "http.disconnect":
                return

            if message["type"] != "http.request":
                continue

            chunk = message.get("body", b"")

            if len(body) + len(chunk) > self.max_body_size:
                await self._reject_request(send)
                return

            body.extend(chunk)

            if not message.get("more_body", False):
                break

        # Replay the bounded body for FastAPI's normal request processing.
        body_bytes = bytes(body)
        body_sent = False

        async def replay_receive():
            nonlocal body_sent

            if not body_sent:
                body_sent = True

                return {
                    "type": "http.request",
                    "body": body_bytes,
                    "more_body": False,
                }

            return await receive()

        await self.app(scope, replay_receive, send)

    async def _reject_request(
            self,
            send: Send,
            status_code: int = 413,
            detail: str | None = None,
    ) -> None:
        if detail is None:
            detail = (
                "Request body too large. "
                f"Maximum request size is {self.max_body_size} bytes."
            )

        body = (
                b'{"detail":"'
                + detail.encode("utf-8")
                + b'"}'
        )

        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )

        await send(
            {
                "type": "http.response.body",
                "body": body,
            }
        )
