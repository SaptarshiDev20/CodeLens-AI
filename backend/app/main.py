from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.health import router as health_router
from app.api.routes.reviews import router as reviews_router


app = FastAPI(
    title="CodeLens AI",
    description="An AI-powered code review and analysis platform.",
    version="0.1.0",
)

# Allow the future React development server to communicate with this API.
# Add the production frontend origin here when the application is deployed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Keep API endpoints grouped under a versioned prefix.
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
