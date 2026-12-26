"""Maatram Volunteering & Gamification Portal — FastAPI Master Application."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from src.api.v1.router import api_v1_router
from src.core.config import settings
from src.core.database import AsyncSessionLocal, close_db_connections
from src.core.exceptions import (
    DomainException,
    domain_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from src.core.logging import logger
from src.core.rate_limiter import pg_rate_limiter
from src.core.timing_middleware import RequestTimingMiddleware
from src.services.media_service import media_service
from src.workers.badge_scheduler import badge_scheduler
from src.workers.outbox_worker import outbox_worker
from src.workers.report_export_worker import report_export_worker


async def _run_outbox_worker_loop() -> None:
    """Background processor for transactional outbox communications."""
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await outbox_worker.process_batch(db, batch_size=10)
                await outbox_worker.recover_expired_leases(db)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning(f"Background outbox processor notice: {e}")
        await asyncio.sleep(3)


async def _run_periodic_maintenance() -> None:
    """Run badge evaluation, media recovery and rate limit cleanup every five minutes."""
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await badge_scheduler.run_pending_evaluations(db)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning(f"Background badge scheduler notice: {e}")
        try:
            async with AsyncSessionLocal() as db:
                await media_service.recover_deletions(db)
        except Exception:
            logger.exception("Interrupted media deletion recovery failed")
        if settings.USE_DB_RATE_LIMITER:
            try:
                async with AsyncSessionLocal.begin() as db:
                    await pg_rate_limiter.purge_expired(db)
            except Exception:
                logger.exception("Expired rate limit cleanup failed")
        await asyncio.sleep(300)


async def _run_report_export_worker_loop() -> None:
    """Durable background processor, lease-recovery, and cleanup loop for report exports."""
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await report_export_worker.recover_expired_leases(db)
                await report_export_worker.process_batch(
                    db, batch_size=5, session_factory=AsyncSessionLocal
                )
                await report_export_worker.cleanup_expired_artifacts(db)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning(f"Background report export worker notice: {e}")
        await asyncio.sleep(3)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Application lifespan context managing startup initialization and graceful shutdown."""
    logger.info(f"Starting {settings.PROJECT_NAME} [Environment: {settings.ENVIRONMENT}]")
    logger.info(f"API documentation accessible at /docs (OpenAPI prefix: {settings.API_V1_STR})")
    worker_task = asyncio.create_task(_run_outbox_worker_loop())
    scheduler_task = asyncio.create_task(_run_periodic_maintenance())
    export_worker_task = asyncio.create_task(_run_report_export_worker_loop())
    try:
        yield
    finally:
        logger.info("Initiating graceful shutdown...")
        worker_task.cancel()
        scheduler_task.cancel()
        export_worker_task.cancel()
        for t in (worker_task, scheduler_task, export_worker_task):
            try:
                await t
            except asyncio.CancelledError:
                pass
        await close_db_connections()
        logger.info("Application shutdown complete.")


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Centralized REST API backend for Maatram Volunteering & Gamification Portal.",
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# Register Custom Middleware
app.add_middleware(RequestTimingMiddleware)

# Configure Cross-Origin Resource Sharing (CORS)
cors_kwargs: dict[str, Any] = {
    "allow_origins": settings.BACKEND_CORS_ORIGINS,
    "allow_credentials": True,
    "allow_methods": ["*"],
    "allow_headers": ["*"],
}
if settings.ENVIRONMENT == "development":
    cors_kwargs["allow_origin_regex"] = r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"

app.add_middleware(
    CORSMiddleware,
    **cors_kwargs,
)

# Register Exception Handlers
app.add_exception_handler(DomainException, domain_exception_handler)  # type: ignore[arg-type]
app.add_exception_handler(RequestValidationError, validation_exception_handler)  # type: ignore[arg-type]
app.add_exception_handler(Exception, unhandled_exception_handler)

# Mount API Routers
app.include_router(api_v1_router, prefix=settings.API_V1_STR)


@app.get("/", tags=["Root"])
async def root() -> dict[str, Any]:
    """Root metadata discovery endpoint."""
    return {
        "name": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "docs_url": "/docs",
        "health_check": f"{settings.API_V1_STR}/health",
    }


# Resolve included routes and validate the API contract once when constructing the
# application. Otherwise the first requests compile dependencies on the event loop.
app.openapi()
