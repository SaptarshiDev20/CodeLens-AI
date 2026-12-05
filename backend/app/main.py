import logging
from typing import Any, cast

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes.health import router as health_router
from app.api.routes.reviews import router as reviews_router
from app.core.config import get_settings
from app.core.exception_handlers import (
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.middleware.rate_limit import InMemoryRateLimitMiddleware
from app.middleware.request_size_limit import RequestBodyLimitMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware

# Load and validate application configuration.
settings = get_settings()

# Configure application logging.
logging.basicConfig(level=settings.log_level)


# Initialize FastAPI.
app = FastAPI(
    title="CodeLens AI",
    description="An AI-powered code review and analysis platform.",
    version="0.1.0",
    debug=False,
)


# Centralized application error handling.
app.add_exception_handler(
    StarletteHTTPException,
    cast(Any, http_exception_handler),
)

app.add_exception_handler(
    RequestValidationError,
    cast(Any, validation_exception_handler),
)

app.add_exception_handler(
    Exception,
    cast(Any, unhandled_exception_handler),
)


# Configure maximum request-body size.
app.add_middleware(
    cast(Any, RequestBodyLimitMiddleware),
    max_body_size=settings.max_request_body_size,
)

# Configure API rate limiting.
app.add_middleware(
    cast(Any, InMemoryRateLimitMiddleware),
    max_requests=settings.rate_limit_max_requests,
    window_seconds=settings.rate_limit_window_seconds,
)

# Configure allowed frontend origins.
app.add_middleware(
    cast(Any, CORSMiddleware),
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Reject requests with untrusted Host headers.
app.add_middleware(
    cast(Any, TrustedHostMiddleware),
    allowed_hosts=list(settings.allowed_hosts),
)

# Add security headers to HTTP responses.
# Registered last so it wraps the other user middleware.
app.add_middleware(
    cast(Any, SecurityHeadersMiddleware)
)


# Register API routes.
app.include_router(health_router, prefix="/api/v1")
app.include_router(reviews_router, prefix="/api/v1")


@app.get("/", tags=["General"])
async def home() -> dict[str, str]:
    """Return a basic message confirming that the API is running."""
    return {
        "message": "Welcome to CodeLens AI API",
        "status": "running",
        "version": app.version,
    }
