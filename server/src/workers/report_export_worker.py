"""Durable database-backed worker for asynchronous report export generation."""

import asyncio
import contextlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.logging import get_logger
from src.models.reports import ReportExport
from src.services.report_service import report_service

logger = get_logger(__name__)

DEFAULT_EXPORT_LEASE_SECONDS = settings.REPORT_EXPORT_LEASE_SECONDS


class LeaseLostError(RuntimeError):
    """Raised when a worker loses ownership of an active export lease."""


class ReportExportWorker:
    """Claims, heartbeats, executes, recovers, and cleans up async report export jobs."""

    def __init__(
        self,
        worker_id: str | None = None,
        lease_timeout_seconds: int | None = None,
        heartbeat_interval_seconds: float | None = None,
        max_rows: int | None = None,
        max_bytes: int | None = None,
        max_duration_seconds: float | None = None,
    ) -> None:
        self.worker_id = worker_id or f"export_worker_{uuid.uuid4().hex[:8]}"
        self.lease_timeout_seconds = (
            lease_timeout_seconds
            if lease_timeout_seconds is not None
            else settings.REPORT_EXPORT_LEASE_SECONDS
        )
        self.heartbeat_interval_seconds = (
            heartbeat_interval_seconds
            if heartbeat_interval_seconds is not None
            else settings.REPORT_EXPORT_HEARTBEAT_SECONDS
        )
        self.max_rows = max_rows if max_rows is not None else settings.REPORT_EXPORT_MAX_ROWS
        self.max_bytes = max_bytes if max_bytes is not None else settings.REPORT_EXPORT_MAX_BYTES
        self.max_duration_seconds = (
            max_duration_seconds
            if max_duration_seconds is not None
            else settings.REPORT_EXPORT_MAX_DURATION_SECONDS
        )

    async def claim_batch(self, db: AsyncSession, batch_size: int = 5) -> list[ReportExport]:
        """Claim PENDING or expired-lease PROCESSING jobs in a short transaction."""
        now = datetime.now(UTC)
        lease_cutoff = now - timedelta(seconds=self.lease_timeout_seconds)

        stmt = (
            select(ReportExport)
            .where(
                or_(
                    ReportExport.status == "PENDING",
                    (ReportExport.status == "PROCESSING")
                    & (
                        (ReportExport.locked_at.is_(None)) | (ReportExport.locked_at < lease_cutoff)
                    ),
                )
            )
            .order_by(ReportExport.created_at.asc())
            .with_for_update(skip_locked=True)
            .limit(batch_size)
        )
        jobs = list((await db.execute(stmt)).scalars().all())
        claimed: list[ReportExport] = []

        for job in jobs:
            if job.status == "PROCESSING" and job.attempts >= job.max_attempts:
                job.status = "FAILED"
                job.locked_at = None
                job.worker_id = None
                job.artifact_bytes = None
                job.error_message = (
                    job.error_message or ""
                ) + " [Lease expired after maximum attempts]"
                continue

            job.status = "PROCESSING"
            job.worker_id = self.worker_id
            job.locked_at = now
            if job.started_at is None:
                job.started_at = now
            job.attempts += 1
            job.error_message = None
            claimed.append(job)

        if jobs:
            await db.commit()
        return claimed

    async def renew_lease(self, db: AsyncSession, export_id: uuid.UUID) -> bool:
        """Conditionally extend locked_at only if this worker still owns the PROCESSING lease."""
        stmt = (
            update(ReportExport)
            .where(
                ReportExport.id == export_id,
                ReportExport.worker_id == self.worker_id,
                ReportExport.status == "PROCESSING",
            )
            .values(locked_at=datetime.now(UTC))
        )
        res = await db.execute(stmt)
        await db.commit()
        return (cast(CursorResult[Any], res).rowcount or 0) == 1

    async def _heartbeat_loop(
        self,
        session_factory: Callable[[], Any],
        export_id: uuid.UUID,
        lost_lease_event: asyncio.Event,
    ) -> None:
        """Periodically renew the lease in short independent transactions."""
        while not lost_lease_event.is_set():
            await asyncio.sleep(self.heartbeat_interval_seconds)
            try:
                async with session_factory() as hb_db:
                    renewed = await self.renew_lease(hb_db, export_id)
                if not renewed:
                    lost_lease_event.set()
                    break
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(f"Heartbeat renewal error for {export_id}: {exc}")

    async def _publish_completed(
        self,
        db: AsyncSession,
        export_id: uuid.UUID,
        file_bytes: bytes,
        filename: str,
        record_count: int,
    ) -> bool:
        """Atomically publish artifact and COMPLETED status only if still lease owner."""
        stmt = (
            update(ReportExport)
            .where(
                ReportExport.id == export_id,
                ReportExport.worker_id == self.worker_id,
                ReportExport.status == "PROCESSING",
            )
            .values(
                artifact_bytes=file_bytes,
                artifact_filename=filename,
                record_count=record_count,
                completed_at=datetime.now(UTC),
                status="COMPLETED",
                error_message=None,
                locked_at=None,
                worker_id=None,
            )
        )
        res = await db.execute(stmt)
        await db.commit()
        return (cast(CursorResult[Any], res).rowcount or 0) == 1

    async def _publish_failed(
        self,
        db: AsyncSession,
        export_id: uuid.UUID,
        error_message: str,
    ) -> bool:
        """Atomically record FAILED status only if this worker still owns the lease."""
        stmt = (
            update(ReportExport)
            .where(
                ReportExport.id == export_id,
                ReportExport.worker_id == self.worker_id,
                ReportExport.status == "PROCESSING",
            )
            .values(
                status="FAILED",
                error_message=error_message[:1000],
                artifact_bytes=None,
                locked_at=None,
                worker_id=None,
            )
        )
        res = await db.execute(stmt)
        await db.commit()
        return (cast(CursorResult[Any], res).rowcount or 0) == 1

    async def process_job(
        self,
        db: AsyncSession | None,
        job: ReportExport,
        *,
        session_factory: Callable[[], Any] | None = None,
    ) -> bool:
        """Execute a claimed export job with decoupled read, CPU, heartbeat, and publish."""
        export_id = job.id
        report_type = job.report_type
        parameters = dict(job.parameters or {})
        lost_lease_event = asyncio.Event()
        hb_task: asyncio.Task[None] | None = None

        try:
            # 1. Short read transaction: collect paginated rows, then release DB transaction/conn
            if session_factory is not None:
                async with session_factory() as read_db:
                    norm_type, headers, data_rows = await report_service.collect_report_rows(
                        read_db, report_type, parameters, max_rows=self.max_rows
                    )
                    await read_db.commit()
            else:
                assert db is not None
                norm_type, headers, data_rows = await report_service.collect_report_rows(
                    db, report_type, parameters, max_rows=self.max_rows
                )
                await db.commit()

            # 2. CPU workbook generation outside DB transaction, guarded by heartbeat & timeout
            if session_factory is not None and self.heartbeat_interval_seconds > 0:
                hb_task = asyncio.create_task(
                    self._heartbeat_loop(session_factory, export_id, lost_lease_event)
                )

            async def _build_with_lease_check() -> tuple[bytes, str, int]:
                result = await report_service.build_excel_bytes(
                    norm_type, headers, data_rows, max_bytes=self.max_bytes
                )
                if lost_lease_event.is_set():
                    raise LeaseLostError("Worker lost processing lease during workbook generation.")
                return result

            try:
                file_bytes, filename, record_count = await asyncio.wait_for(
                    _build_with_lease_check(),
                    timeout=self.max_duration_seconds,
                )
            except TimeoutError as exc:
                raise RuntimeError(
                    f"Export exceeded maximum allowed duration ({self.max_duration_seconds}s)."
                ) from exc
            finally:
                if hb_task is not None:
                    hb_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await hb_task

            if not file_bytes:
                raise RuntimeError("Generated report artifact is empty.")
            if lost_lease_event.is_set():
                raise LeaseLostError("Worker lost processing lease before publishing.")

            # 3. Short ownership-checked publish transaction
            if session_factory is not None:
                async with session_factory() as pub_db:
                    published = await self._publish_completed(
                        pub_db, export_id, file_bytes, filename, record_count
                    )
            else:
                assert db is not None
                published = await self._publish_completed(
                    db, export_id, file_bytes, filename, record_count
                )

            if not published:
                logger.warning(
                    f"Worker {self.worker_id} lost lease before completing {export_id}; discarded."
                )
            return published

        except LeaseLostError:
            logger.warning(f"Worker {self.worker_id} aborted {export_id} after lease loss.")
            return False
        except Exception as exc:
            logger.error(f"Report export job {export_id} failed: {exc}")
            if session_factory is not None:
                async with session_factory() as fail_db:
                    await self._publish_failed(fail_db, export_id, str(exc))
            elif db is not None:
                await self._publish_failed(db, export_id, str(exc))
            return False

    async def process_batch(
        self,
        db: AsyncSession,
        batch_size: int = 5,
        *,
        session_factory: Callable[[], Any] | None = None,
    ) -> int:
        """Claim and process a batch of report export jobs."""
        jobs = await self.claim_batch(db, batch_size=batch_size)
        for job in jobs:
            await self.process_job(db, job, session_factory=session_factory)
        return len(jobs)

    async def recover_expired_leases(self, db: AsyncSession) -> int:
        """Requeue or fail abandoned PROCESSING jobs whose worker lease has expired."""
        now = datetime.now(UTC)
        lease_cutoff = now - timedelta(seconds=self.lease_timeout_seconds)

        fail_stmt = (
            update(ReportExport)
            .where(
                ReportExport.status == "PROCESSING",
                ReportExport.attempts >= ReportExport.max_attempts,
                or_(
                    ReportExport.locked_at.is_(None),
                    ReportExport.locked_at < lease_cutoff,
                ),
            )
            .values(
                status="FAILED",
                locked_at=None,
                worker_id=None,
                artifact_bytes=None,
                error_message="Worker lease expired after maximum attempts",
            )
        )
        res_fail = await db.execute(fail_stmt)

        requeue_stmt = (
            update(ReportExport)
            .where(
                ReportExport.status == "PROCESSING",
                ReportExport.attempts < ReportExport.max_attempts,
                or_(
                    ReportExport.locked_at.is_(None),
                    ReportExport.locked_at < lease_cutoff,
                ),
            )
            .values(
                status="PENDING",
                locked_at=None,
                worker_id=None,
            )
        )
        res_req = await db.execute(requeue_stmt)
        await db.commit()
        return int(
            (cast(CursorResult[Any], res_fail).rowcount or 0)
            + (cast(CursorResult[Any], res_req).rowcount or 0)
        )

    async def cleanup_expired_artifacts(self, db: AsyncSession) -> int:
        """Purge stored artifact bytes for expired or failed export jobs."""
        now = datetime.now(UTC)
        stmt = (
            update(ReportExport)
            .where(
                ReportExport.artifact_bytes.is_not(None),
                or_(
                    ReportExport.expires_at < now,
                    ReportExport.status == "FAILED",
                ),
            )
            .values(artifact_bytes=None)
        )
        res = await db.execute(stmt)
        await db.commit()
        return int(cast(CursorResult[Any], res).rowcount or 0)

    async def process_by_id(
        self,
        export_id: uuid.UUID,
        db_provider: Callable[[], Any],
        *,
        session_factory: Callable[[], Any] | None = None,
    ) -> None:
        """Immediate wakeup handler: claims PENDING job and delegates to process_job safely."""
        gen = db_provider()
        db: AsyncSession = await gen.__anext__()
        claimed_job: ReportExport | None = None
        try:
            now = datetime.now(UTC)
            stmt = (
                select(ReportExport)
                .where(
                    ReportExport.id == export_id,
                    ReportExport.status == "PENDING",
                )
                .with_for_update(skip_locked=True)
            )
            job = (await db.execute(stmt)).scalar_one_or_none()
            if not job:
                return

            job.status = "PROCESSING"
            job.worker_id = self.worker_id
            job.locked_at = now
            if job.started_at is None:
                job.started_at = now
            job.attempts += 1
            job.error_message = None
            await db.commit()
            claimed_job = job

            if session_factory is None:
                await self.process_job(db, claimed_job)
                return
        finally:
            try:
                await gen.aclose()
            except Exception:
                pass

        if claimed_job is not None and session_factory is not None:
            await self.process_job(None, claimed_job, session_factory=session_factory)


report_export_worker = ReportExportWorker()
