"""Read-only CLVForge demo application."""
from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

_FRONTEND = Path(__file__).parent.parent.parent / "frontend"

from clvforge.api.routes import analytics, cohorts, customers
from clvforge.core.config import settings
from clvforge.db.session import ping_db
from clvforge.utils.logger import configure_logging, get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    configure_logging(level=settings.log_level, json=settings.log_json)
    log.info(f"Starting {settings.app_name} v{settings.app_version}")

    db_ok = settings.public_demo_enabled and await ping_db()
    if settings.public_demo_enabled and not db_ok:
        log.warning("Database not reachable at startup – proceeding anyway")
    elif db_ok:
        log.info("Database connection OK")

    yield
    log.info(f"{settings.app_name} shutting down")


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    app = FastAPI(
        title="CLVForge API",
        description="Cohort Customer Lifetime Value Engine – BG/NBD + Gamma-Gamma + XGBoost",
        version=settings.app_version,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # ── Middleware ────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api_cors_origins,
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=[],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    # ── Request logging ───────────────────────────────────────────────────
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed = (time.perf_counter() - t0) * 1000
        log.info(f"{request.method} → {response.status_code} ({elapsed:.1f}ms)")
        return response

    # ── Global exception handler ──────────────────────────────────────────
    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": "Invalid request parameters"})

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        log.opt(exception=exc).error("Unhandled API exception")
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    # ── Health check ──────────────────────────────────────────────────────
    @app.get("/health", tags=["health"], summary="Health check")
    async def health() -> dict:
        db_ok = settings.public_demo_enabled and await ping_db()
        return {
            "status": "healthy" if db_ok else ("degraded" if settings.public_demo_enabled else "disabled"),
            "app": settings.app_name,
            "version": settings.app_version,
            "database": "ok" if db_ok else ("unreachable" if settings.public_demo_enabled else "disabled"),
        }

    @app.get("/", tags=["frontend"], include_in_schema=False)
    async def root():
        return FileResponse(str(_FRONTEND / "index.html"))

    # ── Routers ───────────────────────────────────────────────────────────
    PREFIX = "/api/v1"
    if settings.public_demo_enabled:
        app.include_router(customers.router, prefix=PREFIX)
        app.include_router(cohorts.router, prefix=PREFIX)
        app.include_router(analytics.router, prefix=PREFIX)

    # ── Static frontend (must be last) ────────────────────────────────────
    if _FRONTEND.exists():
        app.mount("/static", StaticFiles(directory=str(_FRONTEND)), name="static")

    return app


app = create_app()
