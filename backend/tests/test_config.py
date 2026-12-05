import pytest
from app.core.config import (
    DEFAULT_CORS_ORIGINS,
    get_settings,
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    variables = [
        "APP_ENV",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "CORS_ORIGINS",
        "ALLOWED_HOSTS",
        "MAX_REQUEST_BODY_SIZE",
        "RATE_LIMIT_MAX_REQUESTS",
        "RATE_LIMIT_WINDOW_SECONDS",
        "LOG_LEVEL",
    ]

    for variable in variables:
        monkeypatch.delenv(variable, raising=False)


def test_development_defaults():
    settings = get_settings()

    assert settings.app_env == "development"
    assert settings.gemini_api_key is None
    assert settings.gemini_model is None
    assert settings.cors_origins == DEFAULT_CORS_ORIGINS
    assert settings.max_request_body_size == 1024 * 1024
    assert settings.rate_limit_max_requests == 10
    assert settings.rate_limit_window_seconds == 60
    assert settings.log_level == "INFO"


def test_custom_configuration(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    monkeypatch.setenv(
        "CORS_ORIGINS",
        "http://localhost:8000, http://localhost:5173/",
    )
    monkeypatch.setenv("MAX_REQUEST_BODY_SIZE", "2048")
    monkeypatch.setenv("RATE_LIMIT_MAX_REQUESTS", "20")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "120")
    monkeypatch.setenv("LOG_LEVEL", "debug")

    settings = get_settings()

    assert settings.gemini_api_key == "test-key"
    assert settings.gemini_model == "test-model"
    assert settings.cors_origins == (
        "http://localhost:8000",
        "http://localhost:5173",
    )
    assert settings.max_request_body_size == 2048
    assert settings.rate_limit_max_requests == 20
    assert settings.rate_limit_window_seconds == 120
    assert settings.log_level == "DEBUG"


def test_production_requires_cors_origins(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")

    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        get_settings()


def test_production_accepts_https_origins(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv(
        "CORS_ORIGINS",
        "https://example.com",
    )
    monkeypatch.setenv(
        "ALLOWED_HOSTS",
        "api.example.com",
    )

    settings = get_settings()

    assert settings.app_env == "production"
    assert settings.cors_origins == ("https://example.com",)
    assert settings.allowed_hosts == ("api.example.com",)


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "",
        "http://example.com",
        "https://example.com/path",
        "not-a-valid-origin",
        "https://[invalid",
    ],
)
def test_invalid_production_cors_origins_rejected(
    monkeypatch,
    origin,
):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("CORS_ORIGINS", origin)

    with pytest.raises(ValueError):
        get_settings()


def test_invalid_environment_rejected(monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")

    with pytest.raises(
        ValueError,
        match="APP_ENV",
    ):
        get_settings()


def test_invalid_log_level_rejected(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "INVALID")

    with pytest.raises(
        ValueError,
        match="LOG_LEVEL",
    ):
        get_settings()


@pytest.mark.parametrize(
    "value",
    ["invalid", "0", "-10"],
)
def test_invalid_positive_integer_configuration_rejected(
    monkeypatch,
    value,
):
    monkeypatch.setenv("MAX_REQUEST_BODY_SIZE", value)

    with pytest.raises(
        ValueError,
        match="MAX_REQUEST_BODY_SIZE",
    ):
        get_settings()


def test_blank_integer_configuration_uses_default(monkeypatch):
    monkeypatch.setenv("MAX_REQUEST_BODY_SIZE", " ")

    settings = get_settings()

    assert settings.max_request_body_size == 1024 * 1024


def test_empty_gemini_configuration_becomes_none(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", " ")
    monkeypatch.setenv("GEMINI_MODEL", "")

    settings = get_settings()

    assert settings.gemini_api_key is None
    assert settings.gemini_model is None


def test_empty_cors_configuration_is_rejected(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", " , ")

    with pytest.raises(
        ValueError,
        match="CORS_ORIGINS cannot be empty",
    ):
        get_settings()


def test_production_environment_is_case_insensitive(monkeypatch):
    monkeypatch.setenv("APP_ENV", "PRODUCTION")
    monkeypatch.setenv(
        "CORS_ORIGINS",
        "https://example.com",
    )
    monkeypatch.setenv(
        "ALLOWED_HOSTS",
        "api.example.com",
    )

    settings = get_settings()

    assert settings.app_env == "production"
    assert settings.allowed_hosts == ("api.example.com",)


def test_production_requires_allowed_hosts(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv(
        "CORS_ORIGINS",
        "https://example.com",
    )

    with pytest.raises(
        ValueError,
        match="ALLOWED_HOSTS",
    ):
        get_settings()


def test_empty_allowed_hosts_rejected(monkeypatch):
    monkeypatch.setenv("ALLOWED_HOSTS", " , ")

    with pytest.raises(
        ValueError,
        match="ALLOWED_HOSTS cannot be empty",
    ):
        get_settings()


@pytest.mark.parametrize(
    "host",
    [
        "//",
        ":",
        "api.example.com:443",
        "api.example.com/path",
        "api.example.com?query=1",
        "api.example.com#fragment",
        "user@api.example.com",
        ":password@api.example.com",
        "api*.example.com",
        "[invalid",
        "api.example.com:invalid",
    ],
)
def test_invalid_allowed_hosts_rejected(monkeypatch, host):
    monkeypatch.setenv("ALLOWED_HOSTS", host)

    with pytest.raises(
        ValueError,
        match="Invalid allowed host",
    ):
        get_settings()


def test_valid_ipv6_allowed_host(monkeypatch):
    monkeypatch.setenv("ALLOWED_HOSTS", "[::1]")

    settings = get_settings()

    assert settings.allowed_hosts == ("[::1]",)
