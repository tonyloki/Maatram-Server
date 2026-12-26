"""Administrative reporting and data export API routes."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_db, require_role, verify_csrf
from src.core import database
from src.core.exceptions import DomainException, ForbiddenException, NotFoundException
from src.models.reports import ReportExport
from src.models.users import User
from src.repositories.report_repo import report_repository
from src.schemas.admin import VolunteerStats
from src.schemas.report import (
    InactiveVolunteerReportResponse,
    ReportExportRequest,
    ReportExportResponse,
)
from src.services.report_service import report_service
from src.workers.report_export_worker import DEFAULT_EXPORT_LEASE_SECONDS, report_export_worker

router = APIRouter(prefix="/reports", tags=["Reporting"])


@router.get(
    "/volunteer-stats",
    response_model=VolunteerStats,
    summary="Get volunteer demographic and category counts (Admin only)",
)
async def get_volunteer_stats(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role("ADMIN", "SUPER_ADMIN"))],
) -> VolunteerStats:
    """Retrieve volunteer distribution statistics across categories."""
    metrics = await report_repository.get_admin_dashboard_metrics(db)
    return VolunteerStats.model_validate(metrics["volunteers"])


@router.get(
    "/contribution-hours",
    summary="Get verified contribution hours by event category (Admin only)",
)
async def get_contribution_hours(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role("ADMIN", "SUPER_ADMIN"))],
    from_date: datetime | None = Query(default=None, description="Start date filter"),
    to_date: datetime | None = Query(default=None, description="End date filter"),
) -> dict[str, Any]:
    """Calculate verified hours grouped by category."""
    metrics = await report_repository.get_admin_dashboard_metrics(db)
    return {
        "engagement": metrics["engagement"],
        "from_date": from_date,
        "to_date": to_date,
    }


@router.get(
    "/inactive-volunteers",
    response_model=InactiveVolunteerReportResponse,
    summary="Detect volunteers with zero activity in the last N days (Admin only)",
)
async def get_inactive_volunteers(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role("ADMIN", "SUPER_ADMIN"))],
    threshold_days: int | None = Query(
        default=None, ge=1, description="Days without attendance threshold"
    ),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
) -> InactiveVolunteerReportResponse:
    """Detect inactive volunteers based on attendance recency threshold."""
    return await report_service.get_inactive_volunteers_report(
        db=db,
        threshold_days=threshold_days,
        page=page,
        limit=limit,
    )


def _ensure_export_access(exp: ReportExport, current_user: User) -> None:
    """Enforce explicit export authorization: creator-private for ADMIN, cross-admin for SUPER_ADMIN."""
    if current_user.role == "SUPER_ADMIN":
        return
    if current_user.role == "ADMIN" and exp.requested_by_user_id == current_user.id:
        return
    raise ForbiddenException(
        "You do not have permission to access another administrator's report export."
    )


def _to_export_response(exp: ReportExport) -> ReportExportResponse:
    has_artifact = bool(exp.status == "COMPLETED" and exp.artifact_bytes)
    return ReportExportResponse(
        export_id=exp.id,
        report_type=exp.report_type,
        status=exp.status,
        record_count=int(exp.record_count or 0) if exp.status == "COMPLETED" else 0,
        error_message=exp.error_message,
        download_url=f"/api/v1/reports/exports/{exp.id}/download" if has_artifact else None,
        created_at=exp.created_at,
        expires_at=exp.expires_at,
    )


@router.post(
    "/export",
    response_model=ReportExportResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger asynchronous report generation job (Admin only)",
    dependencies=[Depends(verify_csrf)],
)
async def trigger_report_export(
    payload: ReportExportRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role("ADMIN", "SUPER_ADMIN"))],
) -> ReportExportResponse:
    """Enqueue a durable asynchronous report export task with atomic active-job deduplication."""
    exp, created = await report_service.create_or_get_active_export(
        db=db,
        user_id=current_user.id,
        report_type=payload.report_type,
        parameters=payload.parameters,
    )
    await db.commit()

    if created:
        db_provider = request.app.dependency_overrides.get(get_db, get_db)
        session_factory = None if get_db in request.app.dependency_overrides else database.AsyncSessionLocal
        background_tasks.add_task(
            report_export_worker.process_by_id,
            exp.id,
            db_provider,
            session_factory=session_factory,
        )

    return _to_export_response(exp)


@router.get(
    "/exports/{export_id}",
    response_model=ReportExportResponse,
    summary="Check report export status (Admin only)",
)
async def get_report_export_status(
    export_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role("ADMIN", "SUPER_ADMIN"))],
) -> ReportExportResponse:
    """Retrieve metadata and status of an enqueued report export."""
    exp = await report_repository.get_report_export_by_id(db, export_id)
    if not exp:
        raise NotFoundException("Report export not found.")
    _ensure_export_access(exp, current_user)
    return _to_export_response(exp)


@router.get(
    "/exports/{export_id}/download",
    summary="Download completed asynchronous report artifact (Admin only)",
)
async def download_report_export(
    export_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role("ADMIN", "SUPER_ADMIN"))],
) -> Response:
    """Download the generated Excel workbook from persistent database storage."""
    exp = await report_repository.get_report_export_by_id(db, export_id)
    if not exp:
        raise NotFoundException("Report export not found.")
    _ensure_export_access(exp, current_user)

    if exp.status != "COMPLETED":
        raise DomainException(
            f"Report export is not ready (current status: {exp.status}).",
            status_code=409,
            code="REPORT_EXPORT_NOT_READY",
        )
    exp_expires = exp.expires_at
    if exp_expires.tzinfo is None:
        exp_expires = exp_expires.replace(tzinfo=UTC)
    if exp_expires < datetime.now(UTC):
        if exp.artifact_bytes is not None:
            exp.artifact_bytes = None
            await db.commit()
        raise DomainException(
            "Report export has expired.",
            status_code=410,
            code="REPORT_EXPORT_EXPIRED",
        )

    if not exp.artifact_bytes:
        raise NotFoundException("Generated report file is missing or expired.")

    filename = exp.artifact_filename or f"{exp.report_type.lower()}_{exp.id}.xlsx"
    return Response(
        content=exp.artifact_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/exports/{export_id}/retry",
    response_model=ReportExportResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry a failed or abandoned report export job (Admin only)",
    dependencies=[Depends(verify_csrf)],
)
async def retry_report_export(
    export_id: uuid.UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role("ADMIN", "SUPER_ADMIN"))],
) -> ReportExportResponse:
    """Safely retry a FAILED or expired-lease PROCESSING export job."""
    exp = await report_repository.get_report_export_by_id(db, export_id)
    if not exp:
        raise NotFoundException("Report export not found.")
    _ensure_export_access(exp, current_user)

    now = datetime.now(UTC)
    lease_cutoff = now - timedelta(seconds=DEFAULT_EXPORT_LEASE_SECONDS)
    if exp.status == "PENDING":
        return _to_export_response(exp)
    if exp.status == "PROCESSING":
        locked = exp.locked_at
        if locked is not None and locked.tzinfo is None:
            locked = locked.replace(tzinfo=UTC)
        if locked is not None and locked >= lease_cutoff:
            return _to_export_response(exp)
    if exp.status == "COMPLETED" and exp.artifact_bytes:
        return _to_export_response(exp)

    exp.status = "PENDING"
    exp.error_message = None
    exp.locked_at = None
    exp.worker_id = None
    exp.artifact_bytes = None
    if exp.attempts >= exp.max_attempts:
        exp.attempts = 0
    await db.commit()

    db_provider = request.app.dependency_overrides.get(get_db, get_db)
    session_factory = None if get_db in request.app.dependency_overrides else database.AsyncSessionLocal
    background_tasks.add_task(
        report_export_worker.process_by_id,
        exp.id,
        db_provider,
        session_factory=session_factory,
    )
    return _to_export_response(exp)
