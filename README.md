# CodeLens AI

**An AI-assisted Python code review platform that combines deterministic static analysis with structured Gemini-powered feedback.**

CodeLens AI accepts Python source code through a FastAPI API, checks it with Python's AST, Ruff, and Bandit, and can add an AI review with Google's Gemini API. The response brings the findings together in a structured report so developers can inspect correctness, maintainability, code-quality, and security concerns in one place.

> **Project status:** Backend development and automated verification are in progress. The current test suite contains 106 tests and has achieved 100% statement and branch coverage in the local development environment. This is a test-coverage result, not a guarantee that the application is vulnerability-free or ready for every production environment.

---

## Contents

- [Highlights](#highlights)
- [How it works](#how-it-works)
- [Architecture](#architecture)
- [Technology stack](#technology-stack)
- [Requirements](#requirements)
- [Getting started](#getting-started)
- [Environment configuration](#environment-configuration)
- [Run the API](#run-the-api)
- [API reference](#api-reference)
- [Security and operational safeguards](#security-and-operational-safeguards)
- [Run quality checks](#run-quality-checks)
- [Project structure](#project-structure)
- [Current limitations and production notes](#current-limitations-and-production-notes)
- [Contributing](#contributing)
- [License](#license)

## Highlights

- **Layered Python analysis:** AST syntax validation, Ruff code-quality checks, and Bandit security analysis.
- **AI-assisted review:** Optional Gemini review with a structured Pydantic response.
- **Graceful AI fallback:** Static-analysis results remain available when Gemini is not configured or cannot complete a review.
- **Consistent API responses:** Typed request and response models, validation, severity summaries, and review identifiers.
- **Request protection:** Configurable request-body limit and per-client-IP rate limiting.
- **Application hardening:** Centralized exception handling, security response headers, and trusted-host validation.
- **Test-focused development:** Automated tests for services, routes, middleware, configuration, and security behaviour.

## How it works

A review request follows this pipeline:

1. **Receive and validate** — FastAPI validates the JSON payload and the request-size middleware enforces the configured body limit.
2. **Check Python syntax** — Python's AST parser checks whether the submitted source can be parsed.
3. **Run static analysis** — for syntactically valid source, the backend invokes Ruff and Bandit and converts their output into normalized findings.
4. **Build the static report** — findings are mapped to severity levels and summarized.
5. **Request AI feedback** — when Gemini credentials and a model are configured, the service sends the source and static findings to Gemini and validates the structured response.
6. **Return the report** — the API returns the review ID, tool results, severity counts, and AI-review status. If AI review is unavailable, the static report can still be returned.

Submitted source code is analyzed as input; the application is designed not to execute the submitted program. The external analysis tools inspect the source file and return findings.

## Architecture

The backend is organized by responsibility:

- **API routes** handle health checks and review submissions.
- **Schemas** define and validate request, finding, and response data.
- **Services** implement static analysis and Gemini integration.
- **Core** contains application configuration and exception handlers.
- **Middleware** applies request-size limits, rate limiting, security headers, and trusted-host checks.
- **Tests** cover the API, services, configuration, and middleware.

## Technology stack

| Area | Technology |
|---|---|
| API framework | FastAPI |
| ASGI server | Uvicorn |
| Data validation | Pydantic |
| Python syntax validation | `ast` |
| Code quality | Ruff |
| Security analysis | Bandit |
| AI review | Google Gen AI SDK (Gemini) |
| Environment configuration | `python-dotenv` |
| Testing | pytest, pytest-cov, HTTPX / FastAPI TestClient |

The dependency files pin the versions used in the current development environment. Review and update pins deliberately, then rerun the full quality checks when upgrading dependencies.

## Requirements

- Python (the current development and test environment uses Python 3.14.3)
- Git
- A Gemini API key and configured Gemini model if AI-powered reviews are required

Static analysis and the API can be used without Gemini credentials; AI review will be reported as not configured.

## Getting started

The following commands use PowerShell on Windows and assume the repository root is the current directory.

### 1. Clone the repository

```powershell
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd CodeLens-AI
```

Replace the placeholder with the URL of your GitHub repository.

### 2. Create and activate a virtual environment

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation scripts, use an approved local execution-policy setup for your machine, or invoke the environment's Python directly:

```powershell
.\.venv\Scripts\python.exe -m pip --version
```

### 3. Install dependencies

Install application and development dependencies:

```powershell
python -m pip install -r .\backend\requirements-dev.txt
```

For an application-only environment, install:

```powershell
python -m pip install -r .\backend\requirements.txt
```

### 4. Create your local environment file

Copy the example file:

```powershell
Copy-Item .\backend\.env.example .\backend\.env
```

Edit `backend/.env` and add your own Gemini credentials if you want AI review. **Never commit this file or share its contents.**

## Environment configuration

The application loads `backend/.env` and also supports process environment variables. Process environment variables can be used by deployment platforms and take precedence over values loaded from the file.

| Variable | Purpose | Development default / requirement |
|---|---|---|
| `APP_ENV` | Application environment | `development`; allowed values: `development`, `production` |
| `GEMINI_API_KEY` | Gemini authentication | Optional; required to enable AI review |
| `GEMINI_MODEL` | Gemini model identifier | Optional; required to enable AI review |
| `CORS_ORIGINS` | Comma-separated browser origins allowed by CORS | `http://localhost:5173,http://localhost:3000` in development; required in production and must use HTTPS |
| `ALLOWED_HOSTS` | Comma-separated API hostnames | `localhost,127.0.0.1,testserver` in development; explicitly required in production |
| `MAX_REQUEST_BODY_SIZE` | Maximum HTTP request-body size in bytes | `1048576` (1 MiB) |
| `RATE_LIMIT_MAX_REQUESTS` | Maximum review requests per client within the window | `10` |
| `RATE_LIMIT_WINDOW_SECONDS` | Rolling rate-limit window in seconds | `60` |
| `LOG_LEVEL` | Python logging level | `INFO` |

Example development configuration (`backend/.env`):

```dotenv
APP_ENV=development
GEMINI_API_KEY=replace-with-your-key
GEMINI_MODEL=replace-with-your-enabled-model-id
CORS_ORIGINS=http://localhost:5173,http://localhost:3000
ALLOWED_HOSTS=localhost,127.0.0.1,testserver
MAX_REQUEST_BODY_SIZE=1048576
RATE_LIMIT_MAX_REQUESTS=10
RATE_LIMIT_WINDOW_SECONDS=60
LOG_LEVEL=INFO
```

For production, configure the real frontend origin and API hostname explicitly. For example, use an HTTPS frontend origin for `CORS_ORIGINS` and the API hostname (without a scheme, path, or port) for `ALLOWED_HOSTS`. Do not copy the example hostnames into a real deployment.

## Run the API

From the repository root:

```powershell
Set-Location .\backend
python -m uvicorn app.main:app --reload
```

The development API is then available at:

- API root: `http://127.0.0.1:8000/`
- Health check: `http://127.0.0.1:8000/api/v1/health`
- Interactive Swagger UI: `http://127.0.0.1:8000/docs`
- OpenAPI schema: `http://127.0.0.1:8000/openapi.json`

The `--reload` option is intended for local development, not production deployment.

## API reference

### `GET /`

Returns a basic API welcome message and running status.

### `GET /api/v1/health`

Returns the backend health status, service name, and application version.

### `POST /api/v1/reviews`

Submits Python code for static analysis and optional AI review.

Example request:

```json
{
  "language": "python",
  "filename": "example.py",
  "code": "def add(a, b):\n    return a + b\n"
}
```

Request fields:

| Field | Type | Description |
|---|---|---|
| `language` | string | Currently supports `python`; defaults to `python` |
| `filename` | string | Display filename; defaults to `submitted_code.py`; maximum 255 characters |
| `code` | string | Source code to review; required, non-empty, and limited to 50,000 characters |

Unknown request fields are rejected. Whitespace-only source code is rejected.

A successful response includes a review ID, status, filename, source length, issue count, severity summary, tools used, findings, and AI-review status. The AI-review status is one of `completed`, `not_configured`, or `failed`.

Example response (illustrative):

```json
{
  "review_id": "00000000-0000-0000-0000-000000000000",
  "status": "completed",
  "message": "Static code analysis completed successfully.",
  "language": "python",
  "filename": "example.py",
  "code_length": 35,
  "total_issues": 0,
  "severity_summary": {
    "high": 0,
    "medium": 0,
    "low": 0
  },
  "tools_used": ["AST", "Ruff", "Bandit"],
  "findings": [],
  "ai_review_status": "not_configured",
  "ai_review_message": "Static analysis completed. Configure GEMINI_API_KEY and GEMINI_MODEL to enable AI review.",
  "ai_review": null
}
```

The response above is an example of the shape, not a promise that every submission will have zero findings. Actual findings and AI status depend on the submitted source and service availability.

Common status codes include:

| Status | Meaning |
|---|---|
| `200` | Review completed and report returned; AI may be completed, unavailable, or failed |
| `400` | Invalid request metadata such as a malformed content-length header, or an untrusted host |
| `413` | HTTP request body exceeds the configured limit |
| `422` | Request validation failed |
| `429` | Review rate limit exceeded; response includes `Retry-After` |
| `503` | Static-analysis capacity is unavailable or static analysis cannot be completed |
| `500` | Unexpected server error; internal details are logged, not returned to the client |

## Security and operational safeguards

The current backend includes the following safeguards:

- **Input validation:** Pydantic validates the review payload, rejects unknown fields, and enforces field length limits.
- **Request-size limit:** The HTTP body is limited by `MAX_REQUEST_BODY_SIZE` (1 MiB by default).
- **Rate limiting:** Review submissions are limited by client IP using a rolling time window (10 requests per 60 seconds by default).
- **Trusted hosts:** `ALLOWED_HOSTS` restricts accepted hostnames. Production requires an explicit list.
- **CORS:** Browser origins are explicitly configured. Production origins must use HTTPS; wildcard origins are rejected.
- **Security response headers:** The middleware sets `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, and `Permissions-Policy`.
- **Centralized errors:** Validation and HTTP errors have consistent responses. Unexpected exceptions are logged while the client receives a generic error message.
- **Bounded static-analysis execution:** The analyzer uses a restricted tool-command mapping, timeouts, output limits, and a concurrency limit.
- **Secret handling:** `.env` files are ignored by Git; `.env.example` contains placeholders only.

### Source-code privacy

When Gemini AI review is enabled, submitted source code and related static-analysis findings are sent to the configured Google Gemini API for processing. Do not submit secrets, credentials, private keys, or code that you are not authorized to share with that external service. Static analysis can run without Gemini configuration.

## Run quality checks

Run these commands from the repository root with the virtual environment activated.

### Lint

```powershell
python -m ruff check backend/app backend/tests
```

### Test suite

```powershell
python -m pytest -v
```

### Statement and branch coverage

```powershell
python -m pytest --cov=app --cov-branch --cov-report=term-missing
```

The current development snapshot has been verified with **106 passing tests, 100% statement coverage, 100% branch coverage, and zero Ruff errors**. Re-run these commands after changing the code or dependencies; coverage and test counts can change as the project evolves.

## Project structure

```text
CodeLens-AI/
├── .gitignore
├── pytest.ini
├── README.md
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── api/
│   │   │   └── routes/
│   │   │       ├── health.py
│   │   │       └── reviews.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   └── exception_handlers.py
│   │   ├── middleware/
│   │   │   ├── rate_limit.py
│   │   │   ├── request_size_limit.py
│   │   │   └── security_headers.py
│   │   ├── schemas/
│   │   │   └── review.py
│   │   └── services/
│   │       ├── ai_review.py
│   │       └── static_analyzer.py
│   └── tests/
│       ├── test_ai_review.py
│       ├── test_config.py
│       ├── test_exception_handlers.py
│       ├── test_health.py
│       ├── test_rate_limit.py
│       ├── test_request_size_limit.py
│       ├── test_reviews.py
│       ├── test_security_headers.py
│       ├── test_static_analyzer.py
│       └── test_trusted_hosts.py
└── (local virtual environment: .venv/)
```

## Current limitations and production notes

- **In-memory rate limiter:** Rate-limit state is local to one application process. Multiple workers or replicas will not share counters. Use a shared backend such as Redis before scaling horizontally.
- **Reverse proxies:** When deployed behind a proxy or load balancer, configure proxy handling and client-IP forwarding deliberately. Do not trust arbitrary forwarded headers; otherwise rate limiting may group users under the proxy address or accept spoofed client addresses.
- **HTTPS termination:** Configure TLS at the production ingress, load balancer, or reverse proxy. The in-process smoke test does not provision or validate a real TLS certificate.
- **Host and CORS values:** Replace example values with the real API hostname and frontend origins before deployment.
- **Resource isolation:** The static analyzer has application-level limits, but production should additionally use process/container CPU, memory, filesystem, and network restrictions.
- **Operational monitoring:** Add deployment-specific health monitoring, structured log collection, metrics, and alerting before exposing the service publicly.

CodeLens AI is under active development. The safeguards above are useful foundations, but automated tests and coverage are not substitutes for deployment review, security assessment, and operational monitoring.

## Contributing

Contributions, bug reports, and improvement suggestions are welcome. Before opening a pull request:

1. Create a focused branch for your change.
2. Add or update tests for changed behaviour.
3. Run Ruff and the complete pytest suite.
4. Check statement and branch coverage.
5. Never include `.env` files, API keys, tokens, or other secrets.

## License

No license has been specified yet. Until a license is added to the repository, all rights remain with the copyright holder and reuse should not be assumed to be permitted.
