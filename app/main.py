"""FastAPI application entry point with lifespan ETL bootstrap and global error handling."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app.api.routes import router as api_router
from app.core.config import BASE_DIR, settings
from app.core.exceptions import PulseBIError
from app.data.ingestion import ingest_datasets


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure raw CSV datasets exist and SQLite database is populated on startup."""
    ingest_datasets(generate_if_missing=True)
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "AI Data Analyst & Business Intelligence Agent with controlled tool calling, "
        "multi-step root-cause analysis, Numerical Grounding Verifier, Glass-Box Execution Trace, "
        "and Interactive Revenue Recovery Simulator."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(PulseBIError)
async def pulsebi_error_handler(_request: Request, exc: PulseBIError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected server error occurred.",
                "detail": str(exc) if settings.environment == "development" else None,
            }
        },
    )


app.include_router(api_router)

FRONTEND_INDEX = BASE_DIR / "frontend" / "index.html"
FAVICON_PATH = BASE_DIR / "frontend" / "favicon.svg"


@app.get("/favicon.svg", include_in_schema=False)
def serve_favicon() -> FileResponse:
    return FileResponse(str(FAVICON_PATH), media_type="image/svg+xml")


@app.get("/", include_in_schema=False)
def serve_frontend() -> FileResponse:
    if FRONTEND_INDEX.exists():
        return FileResponse(str(FRONTEND_INDEX))
    return JSONResponse(
        status_code=200,
        content={"message": "PulseBI API is running. Visit /docs for OpenAPI documentation."},
    )
