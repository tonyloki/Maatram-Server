"""Regression and PostgreSQL concurrency tests for Priority 0.1 reliability fixes."""

import asyncio
import io
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import openpyxl
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.core.security import get_password_hash
from src.models.events import AttendanceRecord, Event, EventRegistration
from src.models.gamification import PointTransaction, VolunteerAchievement
from src.models.reports import ReportExport
from src.models.users import User
from src.models.volunteers import VolunteerProfile
from src.schemas.attendance import AttendanceCorrectionRequest
from src.services.achievement_engine import achievement_engine
from src.services.attendance_service import attendance_service
from src.services.report_service import report_service
from src.workers.report_export_worker import ReportExportWorker, report_export_worker


async def _login_headers(client: AsyncClient, email: str, password: str) -> dict[str, str]:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    csrf = resp.cookies.get("csrf_token") or "test-csrf"
    return {"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf}


@pytest.mark.asyncio
async def test_bug01_and_bug02_export_lease_recovery_retry_and_db_artifact_cleanup(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """BUG-01 & BUG-02: Expired lease recovery, retry, DB artifact storage, and cleanup."""
    admin = User(
        id=uuid.uuid4(),
        email="p01_admin_rec@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role="ADMIN",
        status="APPROVED",
        is_active=True,
    )
    async_db.add(admin)
    await async_db.commit()

    # 1. Simulate a job orphaned in PROCESSING with an expired lease (server restart)
    orphaned = ReportExport(
        id=uuid.uuid4(),
        requested_by_user_id=admin.id,
        report_type="STUDENT_CONTRIBUTION",
        parameters={"cycle_year": 2026},
        request_hash=report_service.compute_request_hash(
            "STUDENT_CONTRIBUTION", {"cycle_year": 2026}
        ),
        status="PROCESSING",
        attempts=1,
        max_attempts=3,
        worker_id="crashed-worker-1",
        locked_at=datetime.now(UTC) - timedelta(seconds=300),
        started_at=datetime.now(UTC) - timedelta(seconds=300),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    async_db.add(orphaned)
    await async_db.commit()

    recovered = await report_export_worker.recover_expired_leases(async_db)
    assert recovered == 1

    await async_db.refresh(orphaned)
    assert orphaned.status == "PENDING"
    assert orphaned.worker_id is None
    assert orphaned.locked_at is None

    # 2. Worker processes recovered job and stores valid .xlsx bytes in DB
    processed = await report_export_worker.process_batch(async_db, batch_size=5)
    assert processed == 1

    await async_db.refresh(orphaned)
    assert orphaned.status == "COMPLETED"
    assert orphaned.artifact_bytes is not None
    assert orphaned.artifact_filename and orphaned.artifact_filename.endswith(".xlsx")
    assert orphaned.completed_at is not None

    wb = openpyxl.load_workbook(io.BytesIO(orphaned.artifact_bytes))
    assert len(wb.sheetnames) >= 1

    # 3. Authenticated download works directly from DB artifact_bytes
    headers = await _login_headers(client, "p01_admin_rec@example.com", "AdminPass123!")
    dl_resp = await client.get(f"/api/v1/reports/exports/{orphaned.id}/download", headers=headers)
    assert dl_resp.status_code == 200
    assert len(dl_resp.content) == len(orphaned.artifact_bytes)

    # 4. Retry on a FAILED job requeues cleanly; exhausted job transitions to FAILED permanently
    failed_job = ReportExport(
        id=uuid.uuid4(),
        requested_by_user_id=admin.id,
        report_type="INACTIVE_VOLUNTEER",
        parameters={},
        request_hash=report_service.compute_request_hash("INACTIVE_VOLUNTEER", {}),
        status="FAILED",
        attempts=1,
        max_attempts=3,
        error_message="Transient failure",
        artifact_bytes=b"stale-bytes",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    async_db.add(failed_job)
    await async_db.commit()

    with patch(
        "src.api.v1.reports.report_export_worker.process_by_id",
        return_value=True,
    ):
        retry_resp = await client.post(
            f"/api/v1/reports/exports/{failed_job.id}/retry",
            headers=headers,
        )
    assert retry_resp.status_code == 202
    assert retry_resp.json()["status"] == "PENDING"

    # Exhausted lease recovery marks FAILED instead of PENDING
    exhausted = ReportExport(
        id=uuid.uuid4(),
        requested_by_user_id=admin.id,
        report_type="ALUMNI_CONTRIBUTION",
        parameters={},
        request_hash=report_service.compute_request_hash("ALUMNI_CONTRIBUTION", {}),
        status="PROCESSING",
        attempts=3,
        max_attempts=3,
        worker_id="crashed-worker-2",
        locked_at=datetime.now(UTC) - timedelta(seconds=300),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    async_db.add(exhausted)
    await async_db.commit()

    await report_export_worker.recover_expired_leases(async_db)
    await async_db.refresh(exhausted)
    assert exhausted.status == "FAILED"
    assert exhausted.artifact_bytes is None

    # 5. Expiration cleanup purges artifact_bytes and download returns error
    orphaned.expires_at = datetime.now(UTC) - timedelta(minutes=5)
    await async_db.commit()
    cleaned = await report_export_worker.cleanup_expired_artifacts(async_db)
    assert cleaned >= 1
    await async_db.refresh(orphaned)
    assert orphaned.artifact_bytes is None
    expired_dl = await client.get(f"/api/v1/reports/exports/{orphaned.id}/download", headers=headers)
    assert expired_dl.status_code in (404, 410)


@pytest.mark.asyncio
async def test_bug03_duplicate_and_distinct_parameter_exports(async_db: AsyncSession) -> None:
    """BUG-03: Identical active requests deduplicate; different parameters create separate jobs."""
    admin = User(
        id=uuid.uuid4(),
        email="p01_admin_dup@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role="ADMIN",
        status="APPROVED",
        is_active=True,
    )
    async_db.add(admin)
    await async_db.commit()

    exp1, created1 = await report_service.create_or_get_active_export(
        async_db, admin.id, "STUDENT_CONTRIBUTION", {"cycle_year": 2026}
    )
    exp2, created2 = await report_service.create_or_get_active_export(
        async_db, admin.id, "STUDENT_CONTRIBUTION", {"cycle_year": 2026}
    )
    exp3, created3 = await report_service.create_or_get_active_export(
        async_db, admin.id, "STUDENT_CONTRIBUTION", {"cycle_year": 2025}
    )

    assert created1 is True
    assert created2 is False
    assert exp2.id == exp1.id
    assert created3 is True
    assert exp3.id != exp1.id


@pytest.mark.asyncio
async def test_bug05_cross_admin_export_authorization(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """BUG-05: ADMIN is creator-private; SUPER_ADMIN has cross-admin access; VOLUNTEER gets 403."""
    admin_a = User(
        id=uuid.uuid4(),
        email="p01_admin_a@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role="ADMIN",
        status="APPROVED",
        is_active=True,
    )
    admin_b = User(
        id=uuid.uuid4(),
        email="p01_admin_b@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role="ADMIN",
        status="APPROVED",
        is_active=True,
    )
    super_admin = User(
        id=uuid.uuid4(),
        email="p01_super@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role="SUPER_ADMIN",
        status="APPROVED",
        is_active=True,
    )
    volunteer = User(
        id=uuid.uuid4(),
        email="p01_vol@example.com",
        password_hash=get_password_hash("VolPass123!"),
        role="VOLUNTEER",
        status="APPROVED",
        is_active=True,
    )
    async_db.add_all([admin_a, admin_b, super_admin, volunteer])
    await async_db.flush()

    exp = ReportExport(
        id=uuid.uuid4(),
        requested_by_user_id=admin_a.id,
        report_type="INACTIVE_VOLUNTEER",
        parameters={},
        request_hash=report_service.compute_request_hash("INACTIVE_VOLUNTEER", {}),
        status="COMPLETED",
        artifact_filename="inactive.xlsx",
        artifact_bytes=b"PK\x03\x04dummy",
        record_count=0,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    async_db.add(exp)
    await async_db.commit()

    h_a = await _login_headers(client, "p01_admin_a@example.com", "AdminPass123!")
    h_b = await _login_headers(client, "p01_admin_b@example.com", "AdminPass123!")
    h_super = await _login_headers(client, "p01_super@example.com", "AdminPass123!")
    h_vol = await _login_headers(client, "p01_vol@example.com", "VolPass123!")

    for headers, expected in [(h_a, 200), (h_b, 403), (h_super, 200), (h_vol, 403)]:
        s_resp = await client.get(f"/api/v1/reports/exports/{exp.id}", headers=headers)
        assert s_resp.status_code == expected, f"status check failed for {expected}: {s_resp.text}"
        d_resp = await client.get(f"/api/v1/reports/exports/{exp.id}/download", headers=headers)
        assert d_resp.status_code == expected, f"download check failed for {expected}: {d_resp.text}"

    # Retry authorization for ADMIN B vs SUPER_ADMIN vs VOLUNTEER
    exp.status = "FAILED"
    await async_db.commit()

    assert (
        await client.post(f"/api/v1/reports/exports/{exp.id}/retry", headers=h_b)
    ).status_code == 403
    assert (
        await client.post(f"/api/v1/reports/exports/{exp.id}/retry", headers=h_vol)
    ).status_code == 403
    with patch("src.api.v1.reports.report_export_worker.process_by_id", return_value=True):
        assert (
            await client.post(f"/api/v1/reports/exports/{exp.id}/retry", headers=h_super)
        ).status_code == 202


@pytest.mark.asyncio
async def test_postgres_real_concurrency_export_claim_dedup_and_attendance_award() -> None:
    """Real PostgreSQL concurrency test for export claiming, dedup index, and EVENT_COMPLETION."""
    pg_url = os.environ.get("MAATRAM_TEST_PG_URL")
    if not pg_url:
        pytest.skip("MAATRAM_TEST_PG_URL not set; skipping isolated PostgreSQL concurrency test.")

    assert "supabase.co" not in pg_url, "Never run integration tests against live Supabase!"

    engine = create_async_engine(pg_url, echo=False)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with session_factory() as db:
            await achievement_engine.ensure_official_catalogue(db)
            admin = User(
                id=uuid.uuid4(),
                email=f"pg_admin_{uuid.uuid4().hex[:8]}@example.com",
                password_hash=get_password_hash("AdminPass123!"),
                role="SUPER_ADMIN",
                status="APPROVED",
                is_active=True,
            )
            vol_user = User(
                id=uuid.uuid4(),
                email=f"pg_vol_{uuid.uuid4().hex[:8]}@example.com",
                password_hash=get_password_hash("VolPass123!"),
                role="VOLUNTEER",
                status="APPROVED",
                is_active=True,
            )
            db.add_all([admin, vol_user])
            await db.flush()

            vp = VolunteerProfile(
                id=uuid.uuid4(),
                user_id=vol_user.id,
                first_name="PG",
                last_name="Tester",
                mobile_number=f"+9198{uuid.uuid4().int % 100000000:08d}",
                age=22,
                gender="MALE",
                category="STUDENT",
            )
            db.add(vp)
            await db.flush()

            now = datetime.now(UTC)
            ev = Event(
                id=uuid.uuid4(),
                title="PG Concurrency Event",
                description="PostgreSQL concurrency verification.",
                category="SCHOOL_VISIT",
                mode="OFFLINE",
                location="Chennai",
                start_time=now - timedelta(hours=2),
                end_time=now - timedelta(hours=1),
                registration_deadline=now - timedelta(hours=3),
                capacity_required=5,
                status="COMPLETED",
                created_by_user_id=admin.id,
            )
            db.add(ev)
            await db.flush()

            reg = EventRegistration(
                id=uuid.uuid4(),
                event_id=ev.id,
                volunteer_profile_id=vp.id,
                status="SELECTED",
                selected_at=now - timedelta(hours=3),
            )
            db.add(reg)
            await db.flush()

            att = AttendanceRecord(
                id=uuid.uuid4(),
                event_registration_id=reg.id,
                check_in_time=now - timedelta(hours=2),
                check_out_time=None,
                duration_minutes=0,
                status="INCOMPLETE",
                verified_by_user_id=admin.id,
            )
            db.add(att)
            await db.commit()

            admin_id = admin.id
            att_id = att.id
            ev_id = ev.id
            ev_start = ev.start_time
            vp_id = vp.id

        # 1. Two concurrent identical export creations -> 1 active row
        async def _create_dup() -> uuid.UUID:
            async with session_factory() as s:
                exp, _ = await report_service.create_or_get_active_export(
                    s, admin_id, "STUDENT_CONTRIBUTION", {"cycle_year": 2026}
                )
                return exp.id

        id1, id2 = await asyncio.gather(_create_dup(), _create_dup())
        assert id1 == id2

        # 2. Two workers racing to claim the same PENDING job -> only 1 succeeds
        worker1 = ReportExportWorker(worker_id="pg-worker-1")
        worker2 = ReportExportWorker(worker_id="pg-worker-2")

        async def _claim(w: ReportExportWorker) -> list[uuid.UUID]:
            async with session_factory() as s:
                jobs = await w.claim_batch(s, batch_size=5)
                return [j.id for j in jobs]

        c1, c2 = await asyncio.gather(_claim(worker1), _claim(worker2))
        claimed_all = c1 + c2
        assert claimed_all.count(id1) == 1

        # 3. Two concurrent attendance corrections (INCOMPLETE -> 60 mins) -> 1 EVENT_COMPLETION tx
        async def _correct() -> None:
            async with session_factory() as s:
                adm = (await s.execute(select(User).where(User.id == admin_id))).scalar_one()
                await attendance_service.correct_attendance(
                    s,
                    att_id,
                    AttendanceCorrectionRequest(
                        new_check_in_time=ev_start,
                        new_check_out_time=ev_start + timedelta(minutes=60),
                        reason="PG concurrent correction test",
                    ),
                    adm,
                )

        await asyncio.gather(_correct(), _correct())

        async with session_factory() as verify_db:
            txs = list(
                (
                    await verify_db.execute(
                        select(PointTransaction).where(
                            PointTransaction.event_id == ev_id,
                            PointTransaction.volunteer_profile_id == vp_id,
                        )
                    )
                )
                .scalars()
                .all()
            )
            ev_completion_txs = [t for t in txs if t.transaction_type == "EVENT_COMPLETION"]
            assert len(ev_completion_txs) == 1
            net_pts = sum(Decimal(str(t.total_points)) for t in txs)
            assert net_pts == Decimal("12.00")

            ach_count = (
                await verify_db.execute(
                    select(func.count(VolunteerAchievement.id)).where(
                        VolunteerAchievement.volunteer_profile_id == vp_id
                    )
                )
            ).scalar_one()
            assert ach_count >= 1
    finally:
        await engine.dispose()
