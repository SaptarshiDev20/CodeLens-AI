import math
import threading
import time
from collections import OrderedDict, deque

from starlette.types import ASGIApp, Receive, Scope, Send

DEFAULT_MAX_REQUESTS = 10
DEFAULT_WINDOW_SECONDS = 60
MAX_TRACKED_CLIENTS = 10_000


class InMemoryRateLimitMiddleware:
    """Apply a per-client rolling-window limit to code review requests."""

    def __init__(
        self,
        app: ASGIApp,
        max_requests: int = DEFAULT_MAX_REQUESTS,
        window_seconds: int = DEFAULT_WINDOW_SECONDS,
        max_tracked_clients: int = MAX_TRACKED_CLIENTS,
    ) -> None:
        if max_requests < 1:
            raise ValueError("max_requests must be at least 1.")

        if window_seconds < 1:
            raise ValueError("window_seconds must be at least 1.")

        if max_tracked_clients < 1:
            raise ValueError("max_tracked_clients must be at least 1.")

        self.app = app
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_tracked_clients = max_tracked_clients

        # Keep memory usage bounded when many client IPs are seen.
        self._requests: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        # Only limit POST requests to the code-review endpoint.
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"] != "/api/v1/reviews"
        ):
            await self.app(scope, receive, send)
            return

        client = scope.get("client")
        client_ip = client[0] if client is not None else "unknown"

        retry_after = self._consume_request(client_ip)

        if retry_after is not None:
            await self._reject_request(send, retry_after)
            return

        await self.app(scope, receive, send)

    def _consume_request(self, client_ip: str) -> int | None:
        """Record an allowed request or return the retry delay."""
        now = time.monotonic()

        with self._lock:
            timestamps = self._requests.get(client_ip)

            if timestamps is None:
                if len(self._requests) >= self.max_tracked_clients:
                    self._requests.popitem(last=False)

                timestamps = deque()
                self._requests[client_ip] = timestamps
            else:
                self._requests.move_to_end(client_ip)

            cutoff = now - self.window_seconds

            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= self.max_requests:
                retry_delay = (
                    timestamps[0] + self.window_seconds - now
                )
                return max(1, math.ceil(retry_delay))

            timestamps.append(now)
            return None

    async def _reject_request(
        self,
        send: Send,
        retry_after: int,
    ) -> None:
        body = (
            b'{"detail":"Rate limit exceeded. '
            b"Please try again later."
            b'"}'
        )

        await send(
            {
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (
                        b"retry-after",
                        str(retry_after).encode("ascii"),
                    ),
                ],
            }
        )

        await send(
            {
                "type": "http.response.body",
                "body": body,
            }
        )
