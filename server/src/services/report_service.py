"""Core domain service for Administrative Reports, SQL Aggregations, and Excel Exports."""

import asyncio
import hashlib
import io
import json
import math
import multiprocessing
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import openpyxl
from openpyxl.styles import Font, PatternFill
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import DomainException
from src.core.logging import get_logger
from src.models.reports import ReportExport
from src.models.users import User
from src.repositories.report_repo import ReportRepository, report_repository
from src.schemas.admin import AdminDashboardResponse
from src.schemas.report import (
    AlumniConsistencyItem,
    AlumniConsistencyReportResponse,
    AlumniContributionItem,
    AlumniContributionReportResponse,
    InactiveVolunteerItem,
    InactiveVolunteerReportResponse,
    InterviewAvailabilityItem,
    InterviewAvailabilityReportResponse,
    OrganisationContributionItem,
    OrganisationContributionReportResponse,
    StudentContributionItem,
    StudentContributionReportResponse,
    YearlyConsistencyMetric,
)

logger = get_logger(__name__)


def sanitize_excel_cell(value: Any) -> Any:
    """Formula Injection (CSV/Excel Injection) prevention rule.

    Prepends single quote "'" if any string starts with '=', '+', '-', or '@'.
    """
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return f"'{value}"
    return value


def _generate_excel_bytes(norm_type: str, headers: list[str], data_rows: list[list[Any]]) -> bytes:
    """Synchronous CPU-bound Excel workbook generator with cell styling and formula sanitization."""
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = norm_type[:30]

    header_fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font

    for row in data_rows:
        sanitized_row = [sanitize_excel_cell(c) for c in row]
        ws.append(sanitized_row)

    stream = io.BytesIO()
    wb.save(stream)
    stream.seek(0)
    return stream.getvalue()


def _mp_generate_excel_worker(
    conn: Any,
    norm_type: str,
    headers: list[str],
    data_rows: list[list[Any]],
    max_bytes: int | None,
) -> None:
    """Subprocess entrypoint for terminable, bounded Excel workbook generation."""
    try:
        file_bytes = _generate_excel_bytes(norm_type, headers, data_rows)
        if max_bytes is not None and len(file_bytes) > max_bytes:
            conn.send(
                (
                    "err",
                    "REPORT_EXPORT_MAX_BYTES_EXCEEDED",
                    f"Generated XLSX artifact ({len(file_bytes)} bytes) exceeds maximum "
                    f"allowed size ({max_bytes} bytes).",
                )
            )
            return
        conn.send(("ok", file_bytes))
    except Exception as exc:
        conn.send(("err", "REPORT_EXPORT_GENERATION_FAILED", str(exc)))
    finally:
        conn.close()


class ReportService:
    """Service generating administrative reports, computing dashboard metrics, and exporting Excel workbooks."""

    SUPPORTED_REPORT_TYPES = {
        "STUDENT_CONTRIBUTIONS",
        "STUDENT_CONTRIBUTION",
        "ALUMNI_CONTRIBUTIONS",
        "ALUMNI_CONTRIBUTION",
        "ALUMNI_CONSISTENCY",
        "ALUMNI_CONSISTENCY_REPORT",
        "INACTIVE_VOLUNTEERS",
        "INACTIVE_VOLUNTEER",
        "INTERVIEW_AVAILABILITY",
        "INTERVIEW_AVAILABILITY_REPORT",
        "ORGANISATION_CONTRIBUTIONS",
        "ORGANISATION_CONTRIBUTION",
    }

    def __init__(self, repo: ReportRepository | None = None) -> None:
        self.repo = repo or report_repository

    def normalize_report_type(self, report_type: str) -> str:
        """Normalize and validate report_type."""
        norm_type = report_type.upper().replace("-", "_").strip()
        if norm_type not in self.SUPPORTED_REPORT_TYPES:
            raise DomainException(
                f"Unknown report type: '{report_type}'.",
                status_code=400,
                code="INVALID_REPORT_TYPE",
            )
        return norm_type

    async def _collect_all_pages(
        self,
        fetch_page: Callable[[int, int], Awaitable[Any]],
        page_size: int = 100,
        max_rows: int | None = None,
    ) -> list[Any]:
        """Iterate through all paginated pages so exports never silently truncate."""
        all_items: list[Any] = []
        page = 1
        while True:
            res = await fetch_page(page, page_size)
            if max_rows is not None and getattr(res, "total", 0) > max_rows:
                raise DomainException(
                    f"Export exceeds maximum allowed row limit ({max_rows} rows; matched {res.total}). "
                    "Please narrow your date range or filters.",
                    status_code=422,
                    code="REPORT_EXPORT_MAX_ROWS_EXCEEDED",
                )
            all_items.extend(res.items)
            if max_rows is not None and len(all_items) > max_rows:
                raise DomainException(
                    f"Export exceeds maximum allowed row limit ({max_rows} rows). "
                    "Please narrow your date range or filters.",
                    status_code=422,
                    code="REPORT_EXPORT_MAX_ROWS_EXCEEDED",
                )
            if page >= res.total_pages or not res.items:
                break
            page += 1
        return all_items

    @staticmethod
    def _parse_optional_datetime(value: Any) -> datetime | None:
        if isinstance(value, datetime):
            return value
        if isinstance(value, str) and value.strip():
            try:
                return datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return None
        return None

    @staticmethod
    def compute_request_hash(report_type: str, parameters: dict[str, Any] | None) -> str:
        """Compute deterministic SHA-256 hash of normalized report type and public parameters."""
        clean_params = {
            k: v for k, v in (parameters or {}).items() if not str(k).startswith("_")
        }
        canonical = json.dumps(
            {"report_type": report_type, "parameters": clean_params},
            sort_keys=True,
            default=str,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    async def create_or_get_active_export(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        report_type: str,
        parameters: dict[str, Any] | None = None,
    ) -> tuple[ReportExport, bool]:
        """Atomically create a PENDING export job or return an existing active duplicate."""
        norm_type = self.normalize_report_type(report_type)
        clean_params = {
            k: v for k, v in (parameters or {}).items() if not str(k).startswith("_")
        }
        req_hash = self.compute_request_hash(norm_type, clean_params)
        expires_at = datetime.now(UTC) + timedelta(days=settings.REPORT_EXPORT_EXPIRE_DAYS)

        existing_stmt = (
            select(ReportExport)
            .where(
                ReportExport.requested_by_user_id == user_id,
                ReportExport.report_type == norm_type,
                ReportExport.request_hash == req_hash,
                ReportExport.status.in_(["PENDING", "PROCESSING"]),
            )
            .order_by(ReportExport.created_at.desc())
            .limit(1)
        )
        existing = (await db.execute(existing_stmt)).scalar_one_or_none()
        if existing is not None:
            return existing, False

        exp = ReportExport(
            requested_by_user_id=user_id,
            report_type=norm_type,
            parameters=clean_params,
            request_hash=req_hash,
            status="PENDING",
            expires_at=expires_at,
        )
        try:
            async with db.begin_nested():
                db.add(exp)
                await db.flush()
            await db.commit()
            await db.refresh(exp)
            return exp, True
        except IntegrityError:
            existing_after = (await db.execute(existing_stmt)).scalar_one_or_none()
            if existing_after is not None:
                return existing_after, False
            raise

    async def get_admin_dashboard(
        self, db: AsyncSession, cycle_year: int | None = None
    ) -> AdminDashboardResponse:
        """Fetch unified admin dashboard statistics."""
        data = await self.repo.get_admin_dashboard_metrics(db, cycle_year=cycle_year)
        return AdminDashboardResponse.model_validate(data)

    async def get_student_contributions_report(
        self,
        db: AsyncSession,
        page: int = 1,
        limit: int = 20,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> StudentContributionReportResponse:
        """Student Contribution Report with pagination."""
        page = max(1, page)
        limit = min(100, max(1, limit))
        skip = (page - 1) * limit

        items_raw, total = await self.repo.get_student_contributions(
            db, skip=skip, limit=limit, start_date=start_date, end_date=end_date
        )
        total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1
        items = [StudentContributionItem.model_validate(i) for i in items_raw]
        return StudentContributionReportResponse(
            items=items,
            total=total,
            page=page,
            limit=limit,
            total_pages=total_pages,
        )

    async def get_alumni_contributions_report(
        self,
        db: AsyncSession,
        page: int = 1,
        limit: int = 20,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> AlumniContributionReportResponse:
        """Alumni Contribution Report with pagination."""
        page = max(1, page)
        limit = min(100, max(1, limit))
        skip = (page - 1) * limit

        items_raw, total = await self.repo.get_alumni_contributions(
            db, skip=skip, limit=limit, start_date=start_date, end_date=end_date
        )
        total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1
        items = [AlumniContributionItem.model_validate(i) for i in items_raw]
        return AlumniContributionReportResponse(
            items=items,
            total=total,
            page=page,
            limit=limit,
            total_pages=total_pages,
        )

    async def get_alumni_consistency_report(
        self,
        db: AsyncSession,
        page: int = 1,
        limit: int = 20,
    ) -> AlumniConsistencyReportResponse:
        """Alumni Participation Consistency Report with pagination."""
        page = max(1, page)
        limit = min(100, max(1, limit))
        skip = (page - 1) * limit

        items_raw, total = await self.repo.get_alumni_consistency(db, skip=skip, limit=limit)
        total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1
        items = [
            AlumniConsistencyItem(
                volunteer_id=i["volunteer_id"],
                alumni_name=i["alumni_name"],
                graduation_batch=i["graduation_batch"],
                employer=i["employer"],
                yearly_metrics=[YearlyConsistencyMetric(**m) for m in i["yearly_metrics"]],
                years_active_count=i["years_active_count"],
                is_consistent=i["is_consistent"],
            )
            for i in items_raw
        ]
        return AlumniConsistencyReportResponse(
            items=items,
            total=total,
            page=page,
            limit=limit,
            total_pages=total_pages,
        )

    async def get_inactive_volunteers_report(
        self,
        db: AsyncSession,
        threshold_days: int | None = None,
        page: int = 1,
        limit: int = 20,
    ) -> InactiveVolunteerReportResponse:
        """Inactive Volunteer Report with configurable threshold.

        Note: settings.INACTIVE_VOLUNTEER_DAYS_THRESHOLD (180 days) is a provisional
        technical default pending official Maatram governance ratification.
        """
        days = threshold_days or settings.INACTIVE_VOLUNTEER_DAYS_THRESHOLD
        page = max(1, page)
        limit = min(100, max(1, limit))
        skip = (page - 1) * limit

        items_raw, total = await self.repo.get_inactive_volunteers(
            db, threshold_days=days, skip=skip, limit=limit
        )
        total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1
        items = [InactiveVolunteerItem.model_validate(i) for i in items_raw]
        return InactiveVolunteerReportResponse(
            threshold_days=days,
            items=items,
            total=total,
            page=page,
            limit=limit,
            total_pages=total_pages,
        )

    async def get_interview_availability_report(
        self,
        db: AsyncSession,
        page: int = 1,
        limit: int = 20,
    ) -> InterviewAvailabilityReportResponse:
        """Interview Availability Report with contact masking."""
        page = max(1, page)
        limit = min(100, max(1, limit))
        skip = (page - 1) * limit

        items_raw, total = await self.repo.get_interview_availability(db, skip=skip, limit=limit)
        total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1
        items = [InterviewAvailabilityItem.model_validate(i) for i in items_raw]
        return InterviewAvailabilityReportResponse(
            items=items,
            total=total,
            page=page,
            limit=limit,
            total_pages=total_pages,
        )

    async def get_organisation_contributions_report(
        self,
        db: AsyncSession,
        page: int = 1,
        limit: int = 20,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> OrganisationContributionReportResponse:
        """Organisation Contribution Report with pagination."""
        page = max(1, page)
        limit = min(100, max(1, limit))
        skip = (page - 1) * limit

        items_raw, total = await self.repo.get_organisation_contributions(
            db, skip=skip, limit=limit, start_date=start_date, end_date=end_date
        )
        total_pages = max(1, math.ceil(total / limit)) if total > 0 else 1
        items = [OrganisationContributionItem.model_validate(i) for i in items_raw]
        return OrganisationContributionReportResponse(
            items=items,
            total=total,
            page=page,
            limit=limit,
            total_pages=total_pages,
        )

    async def collect_report_rows(
        self,
        db: AsyncSession,
        report_type: str,
        parameters: dict[str, Any] | None = None,
        *,
        max_rows: int | None = None,
    ) -> tuple[str, list[str], list[list[Any]]]:
        """Collect all paginated report rows without silently truncating."""
        params = parameters or {}
        norm_type = self.normalize_report_type(report_type)
        start_date = self._parse_optional_datetime(params.get("start_date") or params.get("from_date"))
        end_date = self._parse_optional_datetime(params.get("end_date") or params.get("to_date"))
        threshold_days_raw = params.get("threshold_days")
        threshold_days = int(threshold_days_raw) if threshold_days_raw is not None else None

        headers: list[str] = []
        data_rows: list[list[Any]] = []

        if norm_type in ("STUDENT_CONTRIBUTIONS", "STUDENT_CONTRIBUTION"):
            items = await self._collect_all_pages(
                lambda p, lim: self.get_student_contributions_report(
                    db, page=p, limit=lim, start_date=start_date, end_date=end_date
                ),
                max_rows=max_rows,
            )
            headers = [
                "Volunteer ID",
                "Student Name",
                "College",
                "Department",
                "Batch Year",
                "Maatram Reg No",
                "Events Attended",
                "Hours Credited",
                "Points Earned",
            ]
            for s_itm in items:
                data_rows.append(
                    [
                        str(s_itm.volunteer_id),
                        s_itm.student_name,
                        s_itm.college_name,
                        s_itm.department,
                        s_itm.batch_year or "",
                        s_itm.maatram_reg_number or "",
                        s_itm.events_attended,
                        s_itm.hours_credited,
                        s_itm.points_earned,
                    ]
                )

        elif norm_type in ("ALUMNI_CONTRIBUTIONS", "ALUMNI_CONTRIBUTION"):
            items = await self._collect_all_pages(
                lambda p, lim: self.get_alumni_contributions_report(
                    db, page=p, limit=lim, start_date=start_date, end_date=end_date
                ),
                max_rows=max_rows,
            )
            headers = [
                "Volunteer ID",
                "Alumni Name",
                "Graduation Batch",
                "Employer",
                "Designation",
                "Events Attended",
                "Hours Credited",
                "Points Earned",
            ]
            for a_itm in items:
                data_rows.append(
                    [
                        str(a_itm.volunteer_id),
                        a_itm.alumni_name,
                        a_itm.graduation_batch or "",
                        a_itm.employer or "",
                        a_itm.designation or "",
                        a_itm.events_attended,
                        a_itm.hours_credited,
                        a_itm.points_earned,
                    ]
                )

        elif norm_type in ("ALUMNI_CONSISTENCY", "ALUMNI_CONSISTENCY_REPORT"):
            items = await self._collect_all_pages(
                lambda p, lim: self.get_alumni_consistency_report(db, page=p, limit=lim),
                max_rows=max_rows,
            )
            headers = [
                "Volunteer ID",
                "Alumni Name",
                "Batch",
                "Employer",
                "Years Active",
                "Consistent Volunteer",
            ]
            for c_itm in items:
                data_rows.append(
                    [
                        str(c_itm.volunteer_id),
                        c_itm.alumni_name,
                        c_itm.graduation_batch or "",
                        c_itm.employer or "",
                        c_itm.years_active_count,
                        "YES" if c_itm.is_consistent else "NO",
                    ]
                )

        elif norm_type in ("INACTIVE_VOLUNTEERS", "INACTIVE_VOLUNTEER"):
            items = await self._collect_all_pages(
                lambda p, lim: self.get_inactive_volunteers_report(
                    db, threshold_days=threshold_days, page=p, limit=lim
                ),
                max_rows=max_rows,
            )
            headers = [
                "Volunteer ID",
                "Name",
                "Email",
                "Category",
                "Registration Date",
                "Last Activity Date",
                "Days Inactive",
            ]
            for in_itm in items:
                data_rows.append(
                    [
                        str(in_itm.volunteer_id),
                        in_itm.name,
                        in_itm.email,
                        in_itm.category,
                        in_itm.registration_date.strftime("%Y-%m-%d"),
                        (
                            in_itm.last_activity_date.strftime("%Y-%m-%d")
                            if in_itm.last_activity_date
                            else "Never"
                        ),
                        in_itm.days_inactive,
                    ]
                )

        elif norm_type in ("INTERVIEW_AVAILABILITY", "INTERVIEW_AVAILABILITY_REPORT"):
            items = await self._collect_all_pages(
                lambda p, lim: self.get_interview_availability_report(db, page=p, limit=lim),
                max_rows=max_rows,
            )
            headers = [
                "Volunteer ID",
                "Name",
                "Category",
                "Employer",
                "Designation",
                "Skills",
                "Years Experience",
                "Phone",
                "Email",
                "Contact Masked",
            ]
            for iv_itm in items:
                data_rows.append(
                    [
                        str(iv_itm.volunteer_id),
                        iv_itm.name,
                        iv_itm.category,
                        iv_itm.employer or "",
                        iv_itm.designation or "",
                        ", ".join(iv_itm.skills),
                        iv_itm.experience_years or "",
                        iv_itm.phone_number,
                        iv_itm.email,
                        "YES" if iv_itm.is_contact_masked else "NO",
                    ]
                )

        elif norm_type in ("ORGANISATION_CONTRIBUTIONS", "ORGANISATION_CONTRIBUTION"):
            items = await self._collect_all_pages(
                lambda p, lim: self.get_organisation_contributions_report(
                    db, page=p, limit=lim, start_date=start_date, end_date=end_date
                ),
                max_rows=max_rows,
            )
            headers = [
                "Organisation",
                "Volunteers Count",
                "Events Attended",
                "Hours Credited",
                "Points Earned",
            ]
            for org_itm in items:
                data_rows.append(
                    [
                        org_itm.organisation_name,
                        org_itm.volunteer_count,
                        org_itm.total_events_attended,
                        org_itm.total_hours_credited,
                        org_itm.total_points_earned,
                    ]
                )

        if max_rows is not None and len(data_rows) > max_rows:
            raise DomainException(
                f"Export exceeds maximum allowed row limit ({max_rows} rows).",
                status_code=422,
                code="REPORT_EXPORT_MAX_ROWS_EXCEEDED",
            )

        return norm_type, headers, data_rows

    async def build_excel_bytes(
        self,
        norm_type: str,
        headers: list[str],
        data_rows: list[list[Any]],
        *,
        max_bytes: int | None = None,
    ) -> tuple[bytes, str, int]:
        """Generate sanitized XLSX bytes in a terminable subprocess outside any DB transaction."""
        ctx = multiprocessing.get_context("spawn")
        parent_conn, child_conn = ctx.Pipe(duplex=False)
        proc = ctx.Process(
            target=_mp_generate_excel_worker,
            args=(child_conn, norm_type, headers, data_rows, max_bytes),
            daemon=True,
        )
        proc.start()
        child_conn.close()

        try:
            while proc.is_alive():
                if parent_conn.poll():
                    break
                await asyncio.sleep(0.02)

            if parent_conn.poll():
                payload = parent_conn.recv()
            else:
                await asyncio.to_thread(proc.join, 1.0)
                if parent_conn.poll():
                    payload = parent_conn.recv()
                else:
                    raise RuntimeError(
                        f"Excel generation subprocess exited unexpectedly (code={proc.exitcode})."
                    )

            if payload[0] == "err":
                _, code, message = payload
                status_code = 422 if code == "REPORT_EXPORT_MAX_BYTES_EXCEEDED" else 500
                raise DomainException(message, status_code=status_code, code=code)

            file_bytes: bytes = payload[1]
            filename = f"{norm_type.lower()}_{int(time.time())}.xlsx"
            return file_bytes, filename, len(data_rows)
        except BaseException:
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=1.0)
                if proc.is_alive():
                    proc.kill()
                    proc.join(timeout=1.0)
            raise
        finally:
            parent_conn.close()
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=1.0)

    async def _build_excel_payload(
        self,
        db: AsyncSession,
        report_type: str,
        parameters: dict[str, Any] | None = None,
        *,
        max_rows: int | None = None,
        max_bytes: int | None = None,
    ) -> tuple[bytes, str, int]:
        """Build complete, non-truncated Excel workbook bytes and row count."""
        norm_type, headers, data_rows = await self.collect_report_rows(
            db, report_type, parameters, max_rows=max_rows
        )
        return await self.build_excel_bytes(
            norm_type, headers, data_rows, max_bytes=max_bytes
        )

    async def export_report_to_excel(
        self,
        db: AsyncSession,
        user: User,
        report_type: str,
        parameters: dict[str, Any] | None = None,
    ) -> tuple[bytes, str, ReportExport]:
        """Generate Excel workbook (.xlsx) with Formula Injection Sanitization."""
        params = dict(parameters or {})
        norm_type = self.normalize_report_type(report_type)
        file_bytes, filename, record_count = await self._build_excel_payload(db, norm_type, params)

        expires_at = datetime.now(UTC) + timedelta(days=settings.REPORT_EXPORT_EXPIRE_DAYS)
        export_record = await self.repo.create_report_export(
            db=db,
            requested_by_user_id=user.id,
            report_type=norm_type,
            parameters=params,
            expires_at=expires_at,
        )
        updated_params = dict(export_record.parameters or {})
        updated_params["_record_count"] = record_count
        updated_params["_filename"] = filename
        export_record.parameters = updated_params
        export_record.request_hash = self.compute_request_hash(norm_type, params)
        export_record.record_count = record_count
        export_record.artifact_filename = filename
        export_record.artifact_bytes = file_bytes
        export_record.completed_at = datetime.now(UTC)
        export_record.status = "COMPLETED"
        await db.commit()

        return file_bytes, filename, export_record


report_service = ReportService()
