"""
CLVForge FastAPI application entry point.

Routes
──────
GET  /health
GET  /api/v1/customers              – paginated customer CLV list
GET  /api/v1/customers/{id}         – single customer CLV detail
GET  /api/v1/customers/{id}/rfm     – RFM features
POST /api/v1/customers/batch        – batch CLV lookup
GET  /api/v1/cohorts                – cohort metrics
GET  /api/v1/cohorts/retention-matrix
GET  /api/v1/cohorts/segments
GET  /api/v1/analytics/portfolio-kpis
GET  /api/v1/analytics/clv-distribution
GET  /api/v1/analytics/channel-performance
GET  /api/v1/analytics/revenue-trend
GET  /api/v1/analytics/top-customers
POST /api/v1/pipeline/run           – trigger pipeline
GET  /api/v1/pipeline/runs          – pipeline run history
GET  /api/v1/pipeline/models        – model registry
"""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

_FRONTEND = Path(__file__).parent.parent.parent / "frontend"

from clvforge.api.routes import analytics, cohorts, customers, pipeline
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
    settings.ensure_dirs()
    log.info(f"Starting {settings.app_name} v{settings.app_version}")

    db_ok = await ping_db()
    if not db_ok:
        log.warning("Database not reachable at startup – proceeding anyway")
    else:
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
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    # ── Optional API key auth ─────────────────────────────────────────────
    if settings.api_key:
        @app.middleware("http")
        async def api_key_middleware(request: Request, call_next):
            if request.url.path in {"/health", "/docs", "/redoc", "/openapi.json"}:
                return await call_next(request)
            key = request.headers.get("X-API-Key") or request.query_params.get("api_key")
            if key != settings.api_key:
                return JSONResponse(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    content={"detail": "Invalid or missing API key"},
                )
            return await call_next(request)

    # ── Request logging ───────────────────────────────────────────────────
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed = (time.perf_counter() - t0) * 1000
        log.info(f"{request.method} {request.url.path} → {response.status_code} ({elapsed:.1f}ms)")
        return response

    # ── Global exception handler ──────────────────────────────────────────
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        log.error(f"Unhandled exception on {request.url.path}: {exc}")
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    # ── Health check ──────────────────────────────────────────────────────
    @app.get("/health", tags=["health"], summary="Health check")
    async def health() -> dict:
        db_ok = await ping_db()
        return {
            "status": "healthy" if db_ok else "degraded",
            "app": settings.app_name,
            "version": settings.app_version,
            "database": "ok" if db_ok else "unreachable",
        }

    @app.get("/", tags=["frontend"], include_in_schema=False)
    async def root():
        return FileResponse(str(_FRONTEND / "index.html"))

    # ── Routers ───────────────────────────────────────────────────────────
    PREFIX = "/api/v1"
    app.include_router(customers.router, prefix=PREFIX)
    app.include_router(cohorts.router,   prefix=PREFIX)
    app.include_router(analytics.router, prefix=PREFIX)
    app.include_router(pipeline.router,  prefix=PREFIX)

    # ── Static frontend (must be last) ────────────────────────────────────
    if _FRONTEND.exists():
        app.mount("/static", StaticFiles(directory=str(_FRONTEND)), name="static")

    return app


app = create_app()
