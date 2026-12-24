"""Tests for Priority 0.2.1 fixes: process_by_id safety, subprocess timeout, and config validation."""

import asyncio
import multiprocessing
import os
import time
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.config import Settings
from src.core.security import get_password_hash
from src.models.reports import ReportExport
from src.models.users import User
from src.services.report_service import report_service
from src.workers.report_export_worker import ReportExportWorker


def _slow_mp_excel_worker(conn: object, *args: object) -> None:
    """Top-level spawnable worker that sleeps to test real subprocess termination on timeout."""
    time.sleep(5.0)


def test_export_config_validation_rules() -> None:
    """BUG-03: Invalid export limits or heartbeat >= lease must fail Settings validation."""
    # Valid defaults
    valid = Settings(_env_file=None)
    assert valid.REPORT_EXPORT_MAX_ROWS == 50_000
    assert valid.REPORT_EXPORT_MAX_BYTES == 25 * 1024 * 1024
    assert valid.REPORT_EXPORT_MAX_DURATION_SECONDS == 300.0
    assert valid.REPORT_EXPORT_LEASE_SECONDS == 120
    assert valid.REPORT_EXPORT_HEARTBEAT_SECONDS == 30.0

    for field in (
        "REPORT_EXPORT_MAX_ROWS",
        "REPORT_EXPORT_MAX_BYTES",
        "REPORT_EXPORT_MAX_DURATION_SECONDS",
        "REPORT_EXPORT_LEASE_SECONDS",
        "REPORT_EXPORT_HEARTBEAT_SECONDS",
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{field: 0})
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{field: -5})

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            REPORT_EXPORT_LEASE_SECONDS=30,
            REPORT_EXPORT_HEARTBEAT_SECONDS=30.0,
        )

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            REPORT_EXPORT_LEASE_SECONDS=30,
            REPORT_EXPORT_HEARTBEAT_SECONDS=45.0,
        )


@pytest.mark.asyncio
async def test_subprocess_timeout_terminates_worker_and_leaves_no_artifact(
    async_db: AsyncSession,
) -> None:
    """BUG-02: Timed-out build_excel_bytes terminates its subprocess and stores no partial artifact."""
    admin = User(
        id=uuid.uuid4(),
        email="p021_timeout@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role="ADMIN",
        status="APPROVED",
        is_active=True,
    )
    async_db.add(admin)
    await async_db.commit()

    exp = ReportExport(
        id=uuid.uuid4(),
        requested_by_user_id=admin.id,
        report_type="INACTIVE_VOLUNTEER",
        parameters={"test": "mp-timeout"},
        request_hash=report_service.compute_request_hash(
            "INACTIVE_VOLUNTEER", {"test": "mp-timeout"}
        ),
        status="PENDING",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    async_db.add(exp)
    await async_db.commit()

    spawned_procs: list[multiprocessing.context.SpawnProcess] = []
    orig_ctx = multiprocessing.get_context("spawn")

    class _TrackingCtx:
        def Pipe(self, duplex: bool = False) -> tuple[object, object]:  # noqa: N802
            return orig_ctx.Pipe(duplex=duplex)

        def Process(  # noqa: N802
            self, *args: object, **kwargs: object
        ) -> multiprocessing.context.SpawnProcess:
            proc = orig_ctx.Process(*args, **kwargs)  # type: ignore[arg-type]
            spawned_procs.append(proc)
            return proc

    worker = ReportExportWorker(worker_id="p021-timeout-worker", max_duration_seconds=0.35)
    with (
        patch("src.services.report_service._mp_generate_excel_worker", _slow_mp_excel_worker),
        patch("src.services.report_service.multiprocessing.get_context", return_value=_TrackingCtx()),
    ):
        await worker.process_batch(async_db, batch_size=5)

    assert len(spawned_procs) == 1
    assert not spawned_procs[0].is_alive(), "Timed-out Excel subprocess must be terminated!"

    await async_db.refresh(exp)
    assert exp.status == "FAILED"
    assert exp.artifact_bytes is None
    assert exp.worker_id is None
    assert exp.locked_at is None
    assert exp.error_message and "maximum allowed duration" in exp.error_message.lower()


@pytest.mark.asyncio
async def test_postgres_process_by_id_heartbeat_db_release_and_loop_concurrency() -> None:
    """BUG-01: process_by_id runs heartbeat, releases DB before Excel build, and races safely."""
    pg_url = os.environ.get("MAATRAM_TEST_PG_URL")
    if not pg_url:
        pytest.skip("MAATRAM_TEST_PG_URL not set; skipping isolated PostgreSQL 0.2.1 test.")

    assert "supabase.co" not in pg_url, "Never run integration tests against live Supabase!"

    engine = create_async_engine(pg_url, echo=False)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def _db_provider() -> AsyncGenerator[AsyncSession]:
        async with session_factory() as s:
            yield s

    try:
        async with session_factory() as db:
            admin = User(
                id=uuid.uuid4(),
                email=f"pg_p021_admin_{uuid.uuid4().hex[:8]}@example.com",
                password_hash=get_password_hash("AdminPass123!"),
                role="SUPER_ADMIN",
                status="APPROVED",
                is_active=True,
            )
            db.add(admin)
            await db.commit()
            admin_id = admin.id

        # 1. process_by_id with heartbeat keeps 1.3s job alive (> 1s lease) & releases read DB
        async with session_factory() as db:
            exp1 = ReportExport(
                id=uuid.uuid4(),
                requested_by_user_id=admin_id,
                report_type="INACTIVE_VOLUNTEER",
                parameters={"p021": "hb"},
                request_hash=report_service.compute_request_hash(
                    "INACTIVE_VOLUNTEER", {"p021": "hb"}
                ),
                status="PENDING",
                expires_at=datetime.now(UTC) + timedelta(days=7),
            )
            db.add(exp1)
            await db.commit()
            exp1_id = exp1.id

        w_imm = ReportExportWorker(
            worker_id="pg-p021-imm",
            lease_timeout_seconds=1,
            heartbeat_interval_seconds=0.2,
            max_duration_seconds=10.0,
        )
        w_thief = ReportExportWorker(worker_id="pg-p021-thief", lease_timeout_seconds=1)
        orig_build = report_service.build_excel_bytes
        active_sessions = {"count": 0}

        class _TrackedSessionCtx:
            def __init__(self) -> None:
                self._ctx = session_factory()

            async def __aenter__(self) -> AsyncSession:
                active_sessions["count"] += 1
                return await self._ctx.__aenter__()

            async def __aexit__(self, *args: object) -> None:
                try:
                    await self._ctx.__aexit__(*args)  # type: ignore[arg-type]
                finally:
                    active_sessions["count"] -= 1

        def _tracked_factory() -> _TrackedSessionCtx:
            return _TrackedSessionCtx()

        async def _slow_build_checking_db_released(
            *args: object, **kwargs: object
        ) -> tuple[bytes, str, int]:
            # Read session must already be closed before build_excel_bytes starts
            assert active_sessions["count"] == 0, "DB session leaked into workbook generation!"
            await asyncio.sleep(0.65)
            async with session_factory() as chk_db:
                assert await w_thief.recover_expired_leases(chk_db) == 0
            await asyncio.sleep(0.65)
            return await orig_build(*args, **kwargs)  # type: ignore[arg-type]

        with patch.object(
            report_service, "build_excel_bytes", side_effect=_slow_build_checking_db_released
        ):
            await w_imm.process_by_id(exp1_id, _db_provider, session_factory=_tracked_factory)

        async with session_factory() as verify_db:
            r1 = (
                await verify_db.execute(select(ReportExport).where(ReportExport.id == exp1_id))
            ).scalar_one()
            assert r1.status == "COMPLETED"
            assert r1.artifact_bytes is not None

        # 2. Immediate process_by_id vs background loop claim_batch race -> only 1 processes it
        async with session_factory() as db:
            exp2 = ReportExport(
                id=uuid.uuid4(),
                requested_by_user_id=admin_id,
                report_type="INACTIVE_VOLUNTEER",
                parameters={"p021": "race"},
                request_hash=report_service.compute_request_hash(
                    "INACTIVE_VOLUNTEER", {"p021": "race"}
                ),
                status="PENDING",
                expires_at=datetime.now(UTC) + timedelta(days=7),
            )
            db.add(exp2)
            await db.commit()
            exp2_id = exp2.id

        w_loop = ReportExportWorker(worker_id="pg-p021-loop")

        async def _run_loop_claim() -> int:
            async with session_factory() as s:
                return await w_loop.process_batch(s, batch_size=5, session_factory=session_factory)

        await asyncio.gather(
            w_imm.process_by_id(exp2_id, _db_provider, session_factory=session_factory),
            _run_loop_claim(),
        )

        async with session_factory() as verify_db:
            r2 = (
                await verify_db.execute(select(ReportExport).where(ReportExport.id == exp2_id))
            ).scalar_one()
            assert r2.status == "COMPLETED"
            assert r2.attempts == 1
            assert r2.artifact_bytes is not None
    finally:
        await engine.dispose()
