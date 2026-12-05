import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

# Load backend/.env regardless of the current working directory.
BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BACKEND_DIR / ".env")


DEFAULT_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://localhost:3000",
)

DEFAULT_ALLOWED_HOSTS = (
    "localhost",
    "127.0.0.1",
    "testserver",
)

ALLOWED_ENVIRONMENTS = frozenset({
    "development",
    "production",
})

ALLOWED_LOG_LEVELS = frozenset({
    "DEBUG",
    "INFO",
    "WARNING",
    "ERROR",
    "CRITICAL",
})


@dataclass(frozen=True)
class Settings:
    app_env: str
    gemini_api_key: str | None
    gemini_model: str | None
    cors_origins: tuple[str, ...]
    allowed_hosts: tuple[str, ...]
    max_request_body_size: int
    rate_limit_max_requests: int
    rate_limit_window_seconds: int
    log_level: str


def _read_positive_int(name: str, default: int) -> int:
    raw_value = os.getenv(name)

    if raw_value is None or not raw_value.strip():
        return default

    try:
        value = int(raw_value)
    except ValueError as error:
        raise ValueError(
            f"{name} must be a positive integer."
        ) from error

    if value < 1:
        raise ValueError(
            f"{name} must be a positive integer."
        )

    return value


def _read_cors_origins(app_env: str) -> tuple[str, ...]:
    raw_origins = os.getenv("CORS_ORIGINS")

    if raw_origins is None:
        if app_env == "production":
            raise ValueError(
                "CORS_ORIGINS must be configured in production."
            )

        return DEFAULT_CORS_ORIGINS

    origins = tuple(
        origin.strip().rstrip("/")
        for origin in raw_origins.split(",")
        if origin.strip()
    )

    if not origins:
        raise ValueError("CORS_ORIGINS cannot be empty.")

    if "*" in origins:
        raise ValueError(
            "Wildcard CORS origins are not allowed."
        )

    for origin in origins:
        try:
            parsed = urlsplit(origin)
        except ValueError as error:
            raise ValueError(
                f"Invalid CORS origin: {origin}"
            ) from error

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
        ):
            raise ValueError(
                f"Invalid CORS origin: {origin}"
            )

        if app_env == "production" and parsed.scheme != "https":
            raise ValueError(
                "Production CORS origins must use HTTPS."
            )

    return origins


def _read_allowed_hosts(app_env: str) -> tuple[str, ...]:
    raw_hosts = os.getenv("ALLOWED_HOSTS")

    if raw_hosts is None:
        if app_env == "production":
            raise ValueError(
                "ALLOWED_HOSTS must be configured in production."
            )

        return DEFAULT_ALLOWED_HOSTS

    hosts = tuple(
        host.strip().lower()
        for host in raw_hosts.split(",")
        if host.strip()
    )

    if not hosts:
        raise ValueError("ALLOWED_HOSTS cannot be empty.")

    for host in hosts:
        try:
            parsed = urlsplit(f"//{host}")
            hostname = parsed.hostname
            port = parsed.port
        except ValueError as error:
            raise ValueError(
                f"Invalid allowed host: {host}"
            ) from error

        if (
            not parsed.netloc
            or hostname is None
            or port is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or "*" in host
        ):
            raise ValueError(
                f"Invalid allowed host: {host}"
            )

    return hosts


def get_settings() -> Settings:
    """Read and validate application configuration."""

    app_env = os.getenv(
        "APP_ENV",
        "development",
    ).strip().lower()

    if app_env not in ALLOWED_ENVIRONMENTS:
        raise ValueError(
            "APP_ENV must be development or production."
        )

    log_level = os.getenv(
        "LOG_LEVEL",
        "INFO",
    ).strip().upper()

    if log_level not in ALLOWED_LOG_LEVELS:
        raise ValueError(
            "LOG_LEVEL is not a supported logging level."
        )

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "").strip()

    return Settings(
        app_env=app_env,
        gemini_api_key=api_key or None,
        gemini_model=model or None,
        cors_origins=_read_cors_origins(app_env),
        allowed_hosts=_read_allowed_hosts(app_env),
        max_request_body_size=_read_positive_int(
            "MAX_REQUEST_BODY_SIZE",
            1024 * 1024,
        ),
        rate_limit_max_requests=_read_positive_int(
            "RATE_LIMIT_MAX_REQUESTS",
            10,
        ),
        rate_limit_window_seconds=_read_positive_int(
            "RATE_LIMIT_WINDOW_SECONDS",
            60,
        ),
        log_level=log_level,
    )
