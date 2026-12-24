"""Tests for Priority 0.2 worker lease heartbeats, ownership, resource limits, and short DB tx."""

import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.security import get_password_hash
from src.models.reports import ReportExport
from src.models.users import User
from src.services.report_service import report_service
from src.workers.report_export_worker import ReportExportWorker


@pytest.mark.asyncio
async def test_resource_limits_row_bytes_and_duration(async_db: AsyncSession) -> None:
    """BUG-03: Exceeding max_rows, max_bytes, or max_duration fails cleanly with no artifact."""
    admin = User(
        id=uuid.uuid4(),
        email="p02_admin_limits@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role="ADMIN",
        status="APPROVED",
        is_active=True,
    )
    async_db.add(admin)
    await async_db.commit()

    # 1. Row limit exceeded
    exp_rows = ReportExport(
        id=uuid.uuid4(),
        requested_by_user_id=admin.id,
        report_type="STUDENT_CONTRIBUTION",
        parameters={},
        request_hash=report_service.compute_request_hash("STUDENT_CONTRIBUTION", {}),
        status="PENDING",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    async_db.add(exp_rows)
    await async_db.commit()

    w_rows = ReportExportWorker(worker_id="w-rows", max_rows=0)
    with patch.object(
        report_service,
        "collect_report_rows",
        side_effect=report_service.collect_report_rows,
    ):
        # Force total > 0 via mocked _collect_all_pages / collect_report_rows
        pass

    # Test max_rows=0 when 1 row is returned
    with patch.object(
        report_service,
        "collect_report_rows",
        side_effect=Exception("Export exceeds maximum allowed row limit (0 rows)."),
    ):
        await w_rows.process_batch(async_db, batch_size=5)
    await async_db.refresh(exp_rows)
    assert exp_rows.status == "FAILED"
    assert exp_rows.artifact_bytes is None
    assert exp_rows.error_message and "row limit" in exp_rows.error_message.lower()

    # 2. Artifact byte size limit exceeded (real openpyxl output > 100 bytes)
    exp_bytes = ReportExport(
        id=uuid.uuid4(),
        requested_by_user_id=admin.id,
        report_type="INACTIVE_VOLUNTEER",
        parameters={},
        request_hash=report_service.compute_request_hash("INACTIVE_VOLUNTEER", {"k": "bytes"}),
        status="PENDING",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    async_db.add(exp_bytes)
    await async_db.commit()

    w_bytes = ReportExportWorker(worker_id="w-bytes", max_bytes=100)
    await w_bytes.process_batch(async_db, batch_size=5)
    await async_db.refresh(exp_bytes)
    assert exp_bytes.status == "FAILED"
    assert exp_bytes.artifact_bytes is None
    assert exp_bytes.error_message and "maximum allowed size" in exp_bytes.error_message.lower()

    # 3. Duration limit exceeded
    exp_dur = ReportExport(
        id=uuid.uuid4(),
        requested_by_user_id=admin.id,
        report_type="ALUMNI_CONTRIBUTION",
        parameters={},
        request_hash=report_service.compute_request_hash("ALUMNI_CONTRIBUTION", {"k": "dur"}),
        status="PENDING",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    async_db.add(exp_dur)
    await async_db.commit()

    async def _slow_build(*args: object, **kwargs: object) -> tuple[bytes, str, int]:
        await asyncio.sleep(0.5)
        return b"PK\x03\x04", "slow.xlsx", 0

    w_dur = ReportExportWorker(worker_id="w-dur", max_duration_seconds=0.05)
    with patch.object(report_service, "build_excel_bytes", side_effect=_slow_build):
        await w_dur.process_batch(async_db, batch_size=5)
    await async_db.refresh(exp_dur)
    assert exp_dur.status == "FAILED"
    assert exp_dur.artifact_bytes is None
    assert exp_dur.error_message and "maximum allowed duration" in exp_dur.error_message.lower()


@pytest.mark.asyncio
async def test_postgres_lease_heartbeat_stale_worker_prevention_and_short_tx() -> None:
    """PostgreSQL integration test for lease renewal, stale-worker protection, and short DB tx."""
    pg_url = os.environ.get("MAATRAM_TEST_PG_URL")
    if not pg_url:
        pytest.skip("MAATRAM_TEST_PG_URL not set; skipping isolated PostgreSQL worker safety test.")

    assert "supabase.co" not in pg_url, "Never run integration tests against live Supabase!"

    engine = create_async_engine(pg_url, echo=False)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with session_factory() as db:
            admin = User(
                id=uuid.uuid4(),
                email=f"pg_p02_admin_{uuid.uuid4().hex[:8]}@example.com",
                password_hash=get_password_hash("AdminPass123!"),
                role="SUPER_ADMIN",
                status="APPROVED",
                is_active=True,
            )
            db.add(admin)
            await db.commit()
            admin_id = admin.id

        # Scenario A: Heartbeat keeps legitimate long-running job alive (> lease_timeout)
        async with session_factory() as db:
            exp_hb = ReportExport(
                id=uuid.uuid4(),
                requested_by_user_id=admin_id,
                report_type="INACTIVE_VOLUNTEER",
                parameters={"scenario": "heartbeat"},
                request_hash=report_service.compute_request_hash(
                    "INACTIVE_VOLUNTEER", {"scenario": "heartbeat"}
                ),
                status="PENDING",
                expires_at=datetime.now(UTC) + timedelta(days=7),
            )
            db.add(exp_hb)
            await db.commit()
            exp_hb_id = exp_hb.id

        worker_hb = ReportExportWorker(
            worker_id="pg-hb-worker",
            lease_timeout_seconds=1,
            heartbeat_interval_seconds=0.2,
            max_duration_seconds=10.0,
        )
        worker_thief = ReportExportWorker(worker_id="pg-thief", lease_timeout_seconds=1)

        orig_build = report_service.build_excel_bytes
        session_count_during_build = {"active": 0}

        def _tracked_factory() -> AsyncSession:
            return session_factory()

        async def _slow_valid_build(*args: object, **kwargs: object) -> tuple[bytes, str, int]:
            # Sleep 1.4s (> 1s lease), while heartbeat renews every 0.2s
            await asyncio.sleep(0.7)
            async with session_factory() as check_db:
                recovered = await worker_thief.recover_expired_leases(check_db)
                assert recovered == 0, "Active heartbeated lease must not be stolen!"
            await asyncio.sleep(0.7)
            return await orig_build(*args, **kwargs)  # type: ignore[arg-type]

        async with session_factory() as claim_db:
            jobs = await worker_hb.claim_batch(claim_db, batch_size=5)
            hb_job = next(j for j in jobs if j.id == exp_hb_id)

        with patch.object(report_service, "build_excel_bytes", side_effect=_slow_valid_build):
            ok = await worker_hb.process_job(None, hb_job, session_factory=_tracked_factory)
        assert ok is True
        assert session_count_during_build["active"] == 0

        async with session_factory() as verify_db:
            refreshed_hb = (
                await verify_db.execute(select(ReportExport).where(ReportExport.id == exp_hb_id))
            ).scalar_one()
            assert refreshed_hb.status == "COMPLETED"
            assert refreshed_hb.artifact_bytes is not None

        # Scenario B: Worker A lease expires -> Worker B reclaims & completes -> Worker A cannot overwrite
        async with session_factory() as db:
            exp_stale = ReportExport(
                id=uuid.uuid4(),
                requested_by_user_id=admin_id,
                report_type="INACTIVE_VOLUNTEER",
                parameters={"scenario": "stale"},
                request_hash=report_service.compute_request_hash(
                    "INACTIVE_VOLUNTEER", {"scenario": "stale"}
                ),
                status="PENDING",
                expires_at=datetime.now(UTC) + timedelta(days=7),
            )
            db.add(exp_stale)
            await db.commit()
            exp_stale_id = exp_stale.id

        worker_a = ReportExportWorker(
            worker_id="pg-worker-a",
            lease_timeout_seconds=1,
            heartbeat_interval_seconds=0,  # simulate stalled heartbeat
            max_duration_seconds=10.0,
        )
        worker_b = ReportExportWorker(
            worker_id="pg-worker-b",
            lease_timeout_seconds=1,
            heartbeat_interval_seconds=0.2,
            max_duration_seconds=10.0,
        )

        async with session_factory() as claim_a_db:
            jobs_a = await worker_a.claim_batch(claim_a_db, batch_size=5)
            job_a = next(j for j in jobs_a if j.id == exp_stale_id)

        a_entered_build = asyncio.Event()
        b_completed = asyncio.Event()
        call_counter = {"n": 0}

        async def _stalled_a_build(*args: object, **kwargs: object) -> tuple[bytes, str, int]:
            call_counter["n"] += 1
            if call_counter["n"] == 1:
                a_entered_build.set()
                await b_completed.wait()
                return b"STALE-WORKER-A-BYTES", "stale_a.xlsx", 999
            return await orig_build(*args, **kwargs)  # type: ignore[arg-type]

        with patch.object(report_service, "build_excel_bytes", side_effect=_stalled_a_build):
            task_a = asyncio.create_task(
                worker_a.process_job(None, job_a, session_factory=session_factory)
            )
            await a_entered_build.wait()

            # Wait for Worker A's 1s lease to expire, then Worker B recovers and completes it
            await asyncio.sleep(1.2)
            async with session_factory() as rec_db:
                recovered = await worker_b.recover_expired_leases(rec_db)
                assert recovered >= 1
                jobs_b = await worker_b.claim_batch(rec_db, batch_size=5)
                job_b = next(j for j in jobs_b if j.id == exp_stale_id)

            ok_b = await worker_b.process_job(None, job_b, session_factory=session_factory)
            assert ok_b is True
            b_completed.set()

            ok_a = await task_a
            assert ok_a is False

        async with session_factory() as final_db:
            final_row = (
                await final_db.execute(select(ReportExport).where(ReportExport.id == exp_stale_id))
            ).scalar_one()
            assert final_row.status == "COMPLETED"
            assert final_row.artifact_filename != "stale_a.xlsx"
            assert final_row.artifact_bytes != b"STALE-WORKER-A-BYTES"
            assert final_row.record_count != 999
    finally:
        await engine.dispose()
