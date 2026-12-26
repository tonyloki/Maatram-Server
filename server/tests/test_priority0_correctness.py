"""Isolated reproduction and regression tests for Priority 0 business data correctness bugs."""

import io
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import openpyxl
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import get_password_hash
from src.models.admin import AuditLog
from src.models.events import AttendanceRecord, Event, EventRegistration
from src.models.gamification import PointTransaction, VolunteerAchievement
from src.models.notifications import Notification
from src.models.users import User
from src.models.volunteers import AlumniProfile, StudentProfile, VolunteerProfile
from src.services.achievement_engine import achievement_engine
from src.services.report_service import report_service
from tests.completion_helpers import seed_recap


async def _login_headers(client: AsyncClient, email: str, password: str) -> dict[str, str]:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    csrf = resp.cookies.get("csrf_token") or "test-csrf"
    return {"Authorization": f"Bearer {token}", "X-CSRF-Token": csrf}


@pytest.mark.asyncio
async def test_bug01_incomplete_attendance_correction_and_repeated_adjustments(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """BUG-01: Incomplete attendance correction awards points/badges and preserves append-only ledger."""
    await achievement_engine.ensure_official_catalogue(async_db)

    admin = User(
        id=uuid.uuid4(),
        email="p0_admin1@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role="SUPER_ADMIN",
        status="APPROVED",
        is_active=True,
    )
    vol_user = User(
        id=uuid.uuid4(),
        email="p0_vol1@example.com",
        password_hash=get_password_hash("VolPass123!"),
        role="VOLUNTEER",
        status="APPROVED",
        is_active=True,
    )
    async_db.add_all([admin, vol_user])
    await async_db.flush()
    vol_user_id = vol_user.id

    vp = VolunteerProfile(
        id=uuid.uuid4(),
        user_id=vol_user.id,
        first_name="Priya",
        last_name="K",
        mobile_number="+919900000001",
        age=21,
        gender="FEMALE",
        category="STUDENT",
    )
    async_db.add(vp)
    await async_db.flush()
    vp_id = vp.id

    now = datetime.now(UTC)
    ev = Event(
        id=uuid.uuid4(),
        title="BUG-01 Mentoring Session",
        description="Test event for BUG-01.",
        category="SCHOOL_VISIT",
        mode="OFFLINE",
        location="Chennai",
        start_time=now - timedelta(hours=4),
        end_time=now - timedelta(hours=1),
        registration_deadline=now - timedelta(hours=5),
        capacity_required=10,
        status="ONGOING",
        created_by_user_id=admin.id,
    )
    async_db.add(ev)
    await async_db.flush()
    ev_id = ev.id
    ev_start = ev.start_time

    reg = EventRegistration(
        id=uuid.uuid4(),
        event_id=ev.id,
        volunteer_profile_id=vp.id,
        status="SELECTED",
        selected_at=now - timedelta(hours=5),
    )
    async_db.add(reg)
    await async_db.flush()

    att = AttendanceRecord(
        id=uuid.uuid4(),
        event_registration_id=reg.id,
        check_in_time=ev.start_time,
        check_out_time=None,
        duration_minutes=None,
        status="IN_PROGRESS",
        verified_by_user_id=admin.id,
    )
    async_db.add(att)
    await async_db.flush()
    att_id = att.id
    await async_db.commit()

    headers = await _login_headers(client, "p0_admin1@example.com", "AdminPass123!")

    # 1. Admin completes event -> volunteer becomes INCOMPLETE with 0 points
    recap = await seed_recap(async_db, admin)
    await async_db.commit()
    resp_complete = await client.post(
        f"/api/v1/gamification/events/{ev_id}/complete-and-award",
        json=recap.model_dump(mode="json"),
        headers=headers,
    )
    assert resp_complete.status_code == 200, resp_complete.text

    # 2. Invalid correction (check_out < check_in) rejected with 400
    bad_corr = await client.post(
        f"/api/v1/attendance/{att_id}/correct",
        headers=headers,
        json={
            "new_check_in_time": ev_start.isoformat(),
            "new_check_out_time": (ev_start - timedelta(minutes=10)).isoformat(),
            "reason": "Invalid negative duration test",
        },
    )
    assert bad_corr.status_code in (400, 422)

    # 3. Valid correction to 60 minutes -> COMPLETED, 12.00 pts (10 event + 2 hour), BDG-02 unlocked
    corr_in = ev_start
    resp_corr1 = await client.post(
        f"/api/v1/attendance/{att_id}/correct",
        headers=headers,
        json={
            "new_check_in_time": corr_in.isoformat(),
            "new_check_out_time": (corr_in + timedelta(minutes=60)).isoformat(),
            "reason": "Volunteer forgot to scan check-out QR",
        },
    )
    assert resp_corr1.status_code == 200, resp_corr1.text
    assert resp_corr1.json()["status"] == "COMPLETED"
    assert resp_corr1.json()["duration_minutes"] == 60

    async_db.expire_all()
    pts_1 = (
        await async_db.execute(
            select(func.coalesce(func.sum(PointTransaction.total_points), Decimal("0.00"))).where(
                PointTransaction.volunteer_profile_id == vp_id
            )
        )
    ).scalar_one()
    assert pts_1 == Decimal("12.00")

    # 4. Repeated correction increasing hours: 60 -> 120 mins -> +2.00 pts (total 14.00)
    resp_corr2 = await client.post(
        f"/api/v1/attendance/{att_id}/correct",
        headers=headers,
        json={
            "new_check_in_time": corr_in.isoformat(),
            "new_check_out_time": (corr_in + timedelta(minutes=120)).isoformat(),
            "reason": "Extended mentoring cleanup hour",
        },
    )
    assert resp_corr2.status_code == 200, resp_corr2.text
    async_db.expire_all()
    pts_2 = (
        await async_db.execute(
            select(func.coalesce(func.sum(PointTransaction.total_points), Decimal("0.00"))).where(
                PointTransaction.volunteer_profile_id == vp_id
            )
        )
    ).scalar_one()
    assert pts_2 == Decimal("14.00")

    # 5. Repeated correction reducing hours: 120 -> 90 mins -> -1.00 pt (total 13.00)
    resp_corr3 = await client.post(
        f"/api/v1/attendance/{att_id}/correct",
        headers=headers,
        json={
            "new_check_in_time": corr_in.isoformat(),
            "new_check_out_time": (corr_in + timedelta(minutes=90)).isoformat(),
            "reason": "Corrected actual departure time",
        },
    )
    assert resp_corr3.status_code == 200, resp_corr3.text
    async_db.expire_all()
    txs = (
        await async_db.execute(
            select(PointTransaction)
            .where(PointTransaction.volunteer_profile_id == vp_id)
            .order_by(PointTransaction.created_at)
        )
    ).scalars().all()
    assert len(txs) == 3  # 1 EVENT_COMPLETION + 2 COMPENSATION_REVERSAL (append-only!)
    assert sum(t.total_points for t in txs) == Decimal("13.00")

    # Verify badges (BDG-01 First Spark + BDG-02 Icebreaker) and no duplicate notifications
    earned = (
        await async_db.execute(
            select(VolunteerAchievement).where(VolunteerAchievement.volunteer_profile_id == vp_id)
        )
    ).scalars().all()
    assert len(earned) == 2
    notifs = (
        await async_db.execute(
            select(Notification).where(Notification.user_id == vol_user_id)
        )
    ).scalars().all()
    assert len(notifs) == 2

    # Verify audit trail recorded corrections
    audits = (
        await async_db.execute(
            select(AuditLog).where(AuditLog.action == "ATTENDANCE_CORRECTED")
        )
    ).scalars().all()
    assert len(audits) == 3


@pytest.mark.asyncio
async def test_bug02_excel_export_all_six_paths_no_truncation_101_to_2000(
    async_db: AsyncSession,
) -> None:
    """BUG-02: All 6 Excel export paths export 100% of records (tested at 105 and 2,000 rows)."""
    admin = User(
        id=uuid.uuid4(),
        email="p0_admin_exp@example.com",
        password_hash="hash",
        role="SUPER_ADMIN",
        status="APPROVED",
        is_active=True,
    )
    async_db.add(admin)
    await async_db.flush()

    # Seed 105 students + 105 alumni (across 105 distinct orgs) -> covers all 6 report paths >100
    for i in range(105):
        us = User(
            id=uuid.uuid4(),
            email=f"p0_stu_{i}@example.com",
            password_hash="hash",
            role="VOLUNTEER",
            status="APPROVED",
            is_active=True,
        )
        ua = User(
            id=uuid.uuid4(),
            email=f"p0_alu_{i}@example.com",
            password_hash="hash",
            role="VOLUNTEER",
            status="APPROVED",
            is_active=True,
        )
        async_db.add_all([us, ua])
        await async_db.flush()

        vps = VolunteerProfile(
            id=uuid.uuid4(),
            user_id=us.id,
            first_name=f"Stu{i}",
            last_name="Test",
            mobile_number=f"+9198100{i:05d}",
            age=20,
            gender="MALE",
            category="STUDENT",
        )
        vpa = VolunteerProfile(
            id=uuid.uuid4(),
            user_id=ua.id,
            first_name=f"Alu{i}",
            last_name="Test",
            mobile_number=f"+9198200{i:05d}",
            age=26,
            gender="FEMALE",
            category="ALUMNI",
        )
        async_db.add_all([vps, vpa])
        await async_db.flush()

        async_db.add(
            StudentProfile(
                id=uuid.uuid4(),
                volunteer_profile_id=vps.id,
                college_name="Test College",
                degree="B.E.",
                department="CSE",
                batch_year="2026",
                current_year=3,
                maatram_reg_number=f"REG-2026-{i:04d}",
            )
        )
        async_db.add(
            AlumniProfile(
                id=uuid.uuid4(),
                volunteer_profile_id=vpa.id,
                organisation=f"Org_{i:03d}",
                job_role="Engineer",
                years_of_experience=Decimal("4.0"),
                location="Chennai",
                skills=["Python"],
                college_name="Alumni College",
                degree="B.Tech",
                department="IT",
                batch_year=2020,
                graduation_year=2024,
            )
        )
    await async_db.commit()

    expected_counts = {
        "STUDENT_CONTRIBUTIONS": 105,
        "ALUMNI_CONTRIBUTIONS": 105,
        "ALUMNI_CONSISTENCY": 105,
        "INACTIVE_VOLUNTEERS": 210,
        "INTERVIEW_AVAILABILITY": 105,
        "ORGANISATION_CONTRIBUTIONS": 105,
    }
    for report_type, expected in expected_counts.items():
        excel_bytes, _filename, _rec = await report_service.export_report_to_excel(
            async_db, admin, report_type=report_type
        )
        wb = openpyxl.load_workbook(io.BytesIO(excel_bytes))
        ws = wb.active
        assert ws.max_row - 1 == expected, (
            f"{report_type}: expected {expected} rows, got {ws.max_row - 1}"
        )


@pytest.mark.asyncio
async def test_bug02_large_scale_2000_records_export(async_db: AsyncSession) -> None:
    """BUG-02: Verify 2,000-record Excel export completes without truncation."""
    admin = User(
        id=uuid.uuid4(),
        email="p0_admin_2k@example.com",
        password_hash="hash",
        role="SUPER_ADMIN",
        status="APPROVED",
        is_active=True,
    )
    async_db.add(admin)
    await async_db.flush()

    users = []
    vps = []
    sps = []
    for i in range(2000):
        uid = uuid.uuid4()
        vpid = uuid.uuid4()
        users.append(
            User(
                id=uid,
                email=f"p0_2k_{i}@example.com",
                password_hash="hash",
                role="VOLUNTEER",
                status="APPROVED",
                is_active=True,
            )
        )
        vps.append(
            VolunteerProfile(
                id=vpid,
                user_id=uid,
                first_name=f"S{i}",
                last_name="Bulk",
                mobile_number=f"+9197000{i:05d}",
                age=20,
                gender="MALE",
                category="STUDENT",
            )
        )
        sps.append(
            StudentProfile(
                id=uuid.uuid4(),
                volunteer_profile_id=vpid,
                college_name="Bulk College",
                degree="B.E.",
                department="CSE",
                batch_year="2026",
                current_year=2,
                maatram_reg_number=f"BLK-{i:05d}",
            )
        )
    async_db.add_all(users)
    await async_db.flush()
    async_db.add_all(vps)
    await async_db.flush()
    async_db.add_all(sps)
    await async_db.commit()

    excel_bytes, _filename, _rec = await report_service.export_report_to_excel(
        async_db, admin, report_type="STUDENT_CONTRIBUTIONS"
    )
    wb = openpyxl.load_workbook(io.BytesIO(excel_bytes))
    assert wb.active.max_row - 1 == 2000


@pytest.mark.asyncio
async def test_bug03_async_report_export_lifecycle_download_and_failure_retry(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """BUG-03: Async export uses PENDING -> PROCESSING -> COMPLETED/FAILED, generates file, and downloads."""
    admin = User(
        id=uuid.uuid4(),
        email="p0_admin3@example.com",
        password_hash=get_password_hash("AdminPass123!"),
        role="SUPER_ADMIN",
        status="APPROVED",
        is_active=True,
    )
    vol_u = User(
        id=uuid.uuid4(),
        email="p0_stu_exp@example.com",
        password_hash=get_password_hash("VolPass123!"),
        role="VOLUNTEER",
        status="APPROVED",
        is_active=True,
    )
    async_db.add_all([admin, vol_u])
    await async_db.flush()

    vp = VolunteerProfile(
        id=uuid.uuid4(),
        user_id=vol_u.id,
        first_name="Export",
        last_name="Student",
        mobile_number="+919700000001",
        age=20,
        gender="FEMALE",
        category="STUDENT",
    )
    async_db.add(vp)
    await async_db.flush()
    async_db.add(
        StudentProfile(
            id=uuid.uuid4(),
            volunteer_profile_id=vp.id,
            college_name="Export College",
            degree="B.Tech",
            department="IT",
            batch_year="2026",
            current_year=2,
            maatram_reg_number="REG-2026-EXP",
        )
    )
    await async_db.commit()

    headers = await _login_headers(client, "p0_admin3@example.com", "AdminPass123!")
    vol_headers = await _login_headers(client, "p0_stu_exp@example.com", "VolPass123!")

    # 1. Invalid report type rejected up front
    bad = await client.post(
        "/api/v1/reports/export",
        headers=headers,
        json={"report_type": "NON_EXISTENT_REPORT", "parameters": {}},
    )
    assert bad.status_code == 400

    # 2. Volunteer forbidden from triggering or downloading exports
    forbidden = await client.post(
        "/api/v1/reports/export",
        headers=vol_headers,
        json={"report_type": "STUDENT_CONTRIBUTIONS", "parameters": {}},
    )
    assert forbidden.status_code == 403

    # 3. Valid export starts PENDING -> BackgroundTasks completes it with real file
    resp = await client.post(
        "/api/v1/reports/export",
        headers=headers,
        json={"report_type": "STUDENT_CONTRIBUTIONS", "parameters": {}},
    )
    assert resp.status_code == 202, resp.text
    initial = resp.json()
    assert initial["status"] == "PENDING"
    assert initial["record_count"] == 0
    assert initial["download_url"] is None
    export_id = initial["export_id"]

    # 4. Status endpoint reflects COMPLETED, accurate record_count=1, and download_url
    st = await client.get(f"/api/v1/reports/exports/{export_id}", headers=headers)
    assert st.status_code == 200, st.text
    st_data = st.json()
    assert st_data["status"] == "COMPLETED"
    assert st_data["record_count"] == 1
    assert st_data["download_url"] == f"/api/v1/reports/exports/{export_id}/download"

    # 5. Authenticated download returns real Excel workbook
    dl = await client.get(st_data["download_url"], headers=headers)
    assert dl.status_code == 200, dl.text
    wb = openpyxl.load_workbook(io.BytesIO(dl.content))
    assert wb.active.max_row - 1 == 1

    # 6. Worker failure marks job FAILED, blocks download (409), and retry recovers
    with patch.object(
        report_service, "build_excel_bytes", side_effect=RuntimeError("Simulated disk error")
    ):
        fail_resp = await client.post(
            "/api/v1/reports/export",
            headers=headers,
            json={"report_type": "STUDENT_CONTRIBUTIONS", "parameters": {"tag": "fail-test"}},
        )
        assert fail_resp.status_code == 202
        fail_id = fail_resp.json()["export_id"]

    fail_st = await client.get(f"/api/v1/reports/exports/{fail_id}", headers=headers)
    assert fail_st.status_code == 200
    assert fail_st.json()["status"] == "FAILED"
    assert "Simulated disk error" in (fail_st.json()["error_message"] or "")

    dl_fail = await client.get(f"/api/v1/reports/exports/{fail_id}/download", headers=headers)
    assert dl_fail.status_code == 409

    # Retry succeeds
    retry_resp = await client.post(f"/api/v1/reports/exports/{fail_id}/retry", headers=headers)
    assert retry_resp.status_code == 202
    retry_st = await client.get(f"/api/v1/reports/exports/{fail_id}", headers=headers)
    assert retry_st.status_code == 200
    assert retry_st.json()["status"] == "COMPLETED"
    assert retry_st.json()["record_count"] == 1
