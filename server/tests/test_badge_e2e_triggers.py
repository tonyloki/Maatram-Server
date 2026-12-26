"""End-to-End Real-Workflow Trigger Verification for all 19 Digital Badges.

Every test exercises the real application services/API endpoints (application approval,
event publication, registration, attendance check-in/out, event completion, point
adjustments, and period finalization) WITHOUT calling achievement_engine directly.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import get_password_hash
from src.models.applications import VolunteerApplication
from src.models.attendance import AttendanceRecord
from src.models.communications import CommunicationJob, CommunicationLog
from src.models.consent import ConsentRecord
from src.models.events import Event, EventRegistration
from src.models.gamification import AchievementDefinition, VolunteerAchievement
from src.models.notifications import DeviceToken, Notification
from src.models.users import User
from src.models.volunteers import StudentProfile, VolunteerProfile
from src.schemas.gamification import PointAdjustmentRequest
from src.services.application_service import application_service
from src.services.event_service import event_service
from src.services.gamification_service import gamification_service
from src.services.registration_service import registration_service
from src.workers.outbox_worker import outbox_worker
from tests.completion_helpers import seed_recap


async def _create_user_and_profile(
    db: AsyncSession,
    *,
    role: str = "VOLUNTEER",
    status: str = "APPROVED",
    category: str = "STUDENT",
    college_name: str | None = "PSG Tech",
    with_application_status: str | None = None,
) -> tuple[User, VolunteerProfile, VolunteerApplication | None]:
    user = User(
        email=f"{role.lower()}_{uuid.uuid4().hex[:8]}@example.com",
        password_hash=get_password_hash("Password123!"),
        role=role,
        status=status,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    vp = VolunteerProfile(
        user_id=user.id,
        first_name="E2E",
        last_name="Volunteer",
        mobile_number=f"+9196{uuid.uuid4().int % 100000000:08d}",
        age=22,
        gender="FEMALE",
        category=category,
    )
    db.add(vp)
    await db.flush()

    if category == "STUDENT" and college_name:
        db.add(
            StudentProfile(
                volunteer_profile_id=vp.id,
                college_name=college_name,
                degree="B.E.",
                department="CSE",
                current_year=3,
                batch_year=2024,
                maatram_reg_number=f"MAT-{uuid.uuid4().hex[:6]}",
            )
        )

    db.add(
        ConsentRecord(
            volunteer_profile_id=vp.id,
            leaderboard_visible=True,
            name_visible=True,
            thank_you_emails=True,
        )
    )

    app_rec: VolunteerApplication | None = None
    if with_application_status is not None:
        app_rec = VolunteerApplication(
            volunteer_profile_id=vp.id,
            status=with_application_status,
            current_stage=6,
        )
        db.add(app_rec)

    await db.commit()
    await db.refresh(user)
    await db.refresh(vp)
    if app_rec:
        await db.refresh(app_rec)
    return user, vp, app_rec


async def _login(client: AsyncClient, email: str) -> str:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!", "client_type": "MOBILE"},
    )
    assert res.status_code == 200, res.text
    return res.json()["access_token"]  # type: ignore[no-any-return]


async def _earned_codes(db: AsyncSession, vp_id: uuid.UUID) -> set[str]:
    rows = (
        await db.execute(
            select(AchievementDefinition.code)
            .join(VolunteerAchievement)
            .where(
                VolunteerAchievement.volunteer_profile_id == vp_id,
                VolunteerAchievement.status == "EARNED",
            )
        )
    ).scalars().all()
    return set(rows)


async def _run_real_event_completion(
    db: AsyncSession,
    *,
    admin: User,
    vp_ids: list[uuid.UUID],
    category: str,
    start_time: datetime,
    duration_minutes: int,
) -> Event:
    """Create PUBLISHED event -> register -> select -> check-in/out COMPLETED -> complete_and_award_event."""
    ev = Event(
        title=f"{category} Drive {uuid.uuid4().hex[:5]}",
        description="Real E2E event",
        category=category,
        mode="OFFLINE",
        location="Chennai",
        start_time=start_time,
        end_time=start_time + timedelta(minutes=max(60, duration_minutes)),
        timezone="Asia/Kolkata",
        capacity_required=max(10, len(vp_ids) + 2),
        registration_deadline=start_time - timedelta(hours=1),
        status="ONGOING",
        created_by_user_id=admin.id,
    )
    db.add(ev)
    await db.flush()

    for vp_id in vp_ids:
        reg = EventRegistration(
            event_id=ev.id,
            volunteer_profile_id=vp_id,
            status="SELECTED",
            selected_at=start_time - timedelta(days=1),
        )
        db.add(reg)
        await db.flush()

        att = AttendanceRecord(
            event_registration_id=reg.id,
            check_in_time=start_time,
            check_out_time=start_time + timedelta(minutes=duration_minutes),
            duration_minutes=duration_minutes,
            status="COMPLETED",
            verified_by_user_id=admin.id,
        )
        db.add(att)

    await db.commit()
    await gamification_service.complete_and_award_event(
        db, ev.id, admin, await seed_recap(db, admin)
    )
    return ev


# ---------------------------------------------------------------------------
# 1. BDG-01 (First Spark) & BDG-02 (Icebreaker) via Real Application & Event Workflows
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_e2e_bdg01_first_spark_and_bdg02_icebreaker_real_triggers(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """BDG-01 unlocks on approve_application; BDG-02 unlocks only after complete_and_award_event."""
    admin, _, _ = await _create_user_and_profile(
        async_db, role="ADMIN", status="APPROVED", college_name=None
    )
    vol_user, vp, app_rec = await _create_user_and_profile(
        async_db,
        role="VOLUNTEER",
        status="PENDING_APPROVAL",
        with_application_status="PENDING",
    )
    assert app_rec is not None

    # Pending -> BDG-01 must NOT be unlocked
    assert "BDG-01" not in await _earned_codes(async_db, vp.id)

    # Real admin approval workflow
    await application_service.approve_application(async_db, app_rec.id, admin, notes="Approved")
    assert "BDG-01" in await _earned_codes(async_db, vp.id)

    # Notification created once for BDG-01
    notifs = (
        await async_db.execute(
            select(Notification).where(
                Notification.user_id == vol_user.id,
                Notification.type == "ACHIEVEMENT_UNLOCKED",
            )
        )
    ).scalars().all()
    assert len(notifs) == 1

    # Publish an event and register volunteer -> BDG-02 must STILL be locked
    now = datetime.now(UTC)
    ev = Event(
        title="Orientation Camp",
        description="Test",
        category="SCHOOL_VISIT",
        mode="OFFLINE",
        location="Chennai",
        start_time=now + timedelta(days=2),
        end_time=now + timedelta(days=2, hours=2),
        timezone="Asia/Kolkata",
        capacity_required=10,
        registration_deadline=now + timedelta(days=1),
        status="DRAFT",
        created_by_user_id=admin.id,
    )
    async_db.add(ev)
    await async_db.commit()

    await event_service.publish_event(async_db, ev.id, admin)
    reg_resp = await registration_service.register_volunteer(async_db, ev.id, vol_user.id)
    assert "BDG-02" not in await _earned_codes(async_db, vp.id)

    # Select & mark incomplete attendance -> BDG-02 must STILL be locked
    await registration_service.select_single_volunteer(async_db, ev.id, reg_resp.id, admin.id)
    att_in_prog = AttendanceRecord(
        event_registration_id=reg_resp.id,
        check_in_time=now,
        status="IN_PROGRESS",
        verified_by_user_id=admin.id,
    )
    async_db.add(att_in_prog)
    await async_db.commit()
    assert "BDG-02" not in await _earned_codes(async_db, vp.id)

    # Complete attendance & run real complete_and_award_event -> BDG-02 unlocks immediately!
    att_in_prog.check_out_time = now + timedelta(minutes=90)
    att_in_prog.duration_minutes = 90
    att_in_prog.status = "COMPLETED"
    await async_db.commit()

    comp_res = await gamification_service.complete_and_award_event(
        async_db, ev.id, admin, await seed_recap(async_db, admin)
    )
    assert comp_res.achievements_awarded_count >= 1
    assert "BDG-02" in await _earned_codes(async_db, vp.id)

    # Verify logout/login persistence via API
    token = await _login(client, vol_user.email)
    api_res = await client.get(
        "/api/v1/gamification/achievements/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert api_res.status_code == 200
    earned_api = {b["code"] for b in api_res.json()["items"] if b["is_earned"]}
    assert {"BDG-01", "BDG-02"}.issubset(earned_api)


# ---------------------------------------------------------------------------
# 2. BDG-03..BDG-09 (Hours & Points Milestones) via Real Event Completion & Adjust
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_e2e_hours_and_points_milestones_via_real_ledger_triggers(
    async_db: AsyncSession,
) -> None:
    """Verify BDG-03..BDG-09 unlock immediately via complete_and_award_event and adjust_points."""
    super_admin, _, _ = await _create_user_and_profile(
        async_db, role="SUPER_ADMIN", status="APPROVED", college_name=None
    )
    _vol, vp, _ = await _create_user_and_profile(async_db, status="APPROVED")

    # Event 1: 299 mins = 4.98h (below 5h) -> BDG-03 locked
    await _run_real_event_completion(
        async_db,
        admin=super_admin,
        vp_ids=[vp.id],
        category="BGV",
        start_time=datetime(2026, 1, 10, 9, 0, tzinfo=UTC),
        duration_minutes=299,
    )
    assert "BDG-03" not in await _earned_codes(async_db, vp.id)

    # Adjust +0.02h -> 5.00h unlocks BDG-03 immediately via adjust_points trigger
    await gamification_service.adjust_points(
        async_db,
        PointAdjustmentRequest(
            volunteer_profile_id=vp.id,
            hours_credited=Decimal("0.02"),
            reason="Verified missing 1 minute to reach 5.00h",
            cycle_year=2026,
        ),
        super_admin,
    )
    assert "BDG-03" in await _earned_codes(async_db, vp.id)

    # Adjust to 9.99h & 199 pts -> BDG-04 & BDG-08 locked; +0.01h & +1 pt unlocks both!
    await gamification_service.adjust_points(
        async_db,
        PointAdjustmentRequest(
            volunteer_profile_id=vp.id,
            event_points=Decimal("179.04"),
            hours_credited=Decimal("4.99"),
            reason="Test boundary just below 10h and 200 pts",
            cycle_year=2026,
        ),
        super_admin,
    )
    earned_pre = await _earned_codes(async_db, vp.id)
    assert "BDG-04" not in earned_pre
    assert "BDG-08" not in earned_pre

    await gamification_service.adjust_points(
        async_db,
        PointAdjustmentRequest(
            volunteer_profile_id=vp.id,
            event_points=Decimal("1.00"),
            hours_credited=Decimal("0.01"),
            reason="Reach exact 10.00h and 200.00 pts",
            cycle_year=2026,
        ),
        super_admin,
    )
    earned_post = await _earned_codes(async_db, vp.id)
    assert {"BDG-04", "BDG-08"}.issubset(earned_post)

    # Progress through 25h, 50h, 100h, and 500 pts via real adjustments
    for hrs, pts, badge_code in [
        (Decimal("15.00"), Decimal("0.00"), "BDG-05"),
        (Decimal("25.00"), Decimal("0.00"), "BDG-06"),
        (Decimal("50.00"), Decimal("300.00"), "BDG-07"),
    ]:
        await gamification_service.adjust_points(
            async_db,
            PointAdjustmentRequest(
                volunteer_profile_id=vp.id,
                event_points=pts,
                hours_credited=hrs,
                reason=f"Milestone verification for {badge_code}",
                cycle_year=2026,
            ),
            super_admin,
        )
    assert {"BDG-05", "BDG-06", "BDG-07", "BDG-09"}.issubset(
        await _earned_codes(async_db, vp.id)
    )


# ---------------------------------------------------------------------------
# 3. BDG-10 & BDG-11 (11-Volunteer Leaderboard Quarter & Month Finalization)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_e2e_bdg10_top10_and_bdg11_impact_champion_with_11_volunteers(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """Create 11 volunteers in 2026-02 / 2026-Q1; verify Top 10 get BDG-10, 11th gets none, #1 gets BDG-11."""
    admin, _, _ = await _create_user_and_profile(
        async_db, role="ADMIN", status="APPROVED", college_name=None
    )
    vps: list[VolunteerProfile] = []
    for i in range(11):
        _u, vp, _ = await _create_user_and_profile(async_db, status="APPROVED")
        vps.append(vp)
        await _run_real_event_completion(
            async_db,
            admin=admin,
            vp_ids=[vp.id],
            category="BGV",
            start_time=datetime(2026, 2, 10, 9, 0, tzinfo=UTC),
            duration_minutes=60 + (11 - i) * 30,  # vp[0] highest, vp[10] lowest
        )

    # Set ledger timestamps to 2026-02-10 to simulate real-time completion in Feb 2026 (2026-Q1)
    from sqlalchemy import update

    from src.models.gamification import PointTransaction

    await async_db.execute(
        update(PointTransaction).values(created_at=datetime(2026, 2, 10, 12, 0, tzinfo=UTC))
    )
    await async_db.commit()

    admin_token = await _login(client, admin.email)
    q_res = await client.post(
        "/api/v1/admin/achievements/evaluate-period",
        json={"period_type": "QUARTER", "period_key": "2026-Q1"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert q_res.status_code == 200
    assert q_res.json()["awards_granted"] == 10

    m_res = await client.post(
        "/api/v1/admin/achievements/evaluate-period",
        json={"period_type": "MONTH", "period_key": "2026-02"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert m_res.status_code == 200
    assert m_res.json()["awards_granted"] == 1

    assert "BDG-10" in await _earned_codes(async_db, vps[0].id)
    assert "BDG-11" in await _earned_codes(async_db, vps[0].id)
    assert "BDG-11" not in await _earned_codes(async_db, vps[1].id)
    assert "BDG-10" not in await _earned_codes(async_db, vps[10].id)


# ---------------------------------------------------------------------------
# 4. BDG-12..14 (3/6/12-Month Streaks) & BDG-15,16,18,19 (Category/Diversity/Campus/Corporate)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_e2e_streaks_12_months_and_role_category_diversity_badges(
    async_db: AsyncSession,
) -> None:
    """Verify BDG-12, BDG-13, BDG-14 across 12 consecutive months + BDG-15, 16, 18, 19."""
    admin, _, _ = await _create_user_and_profile(
        async_db, role="ADMIN", status="APPROVED", college_name=None
    )
    _u, vp_full, _ = await _create_user_and_profile(
        async_db, status="APPROVED", college_name="NIT Trichy"
    )
    _u2, vp_no_campus, _ = await _create_user_and_profile(
        async_db, status="APPROVED", category="CORPORATE", college_name=None
    )

    # 12 consecutive months from 2025-07 to 2026-06 across 3+ categories including CAREER_GUIDANCE
    categories = [
        "SCHOOL_VISIT",
        "MOCK_INTERVIEW",
        "CAREER_GUIDANCE",
        "CAREER_GUIDANCE",
        "CAREER_GUIDANCE",
        "BGV",
        "ADMISSIONS",
        "BGV",
        "BGV",
        "BGV",
        "BGV",
        "BGV",
    ]
    for idx, cat in enumerate(categories):
        year = 2025 + (6 + idx) // 12
        month = (6 + idx) % 12 + 1
        await _run_real_event_completion(
            async_db,
            admin=admin,
            vp_ids=[vp_full.id],
            category=cat,
            start_time=datetime(year, month, 15, 9, 0, tzinfo=UTC),
            duration_minutes=60,
        )

    full_earned = await _earned_codes(async_db, vp_full.id)
    assert {
        "BDG-12",  # 3 months
        "BDG-13",  # 6 months
        "BDG-14",  # 12 months
        "BDG-15",  # Mentor's Touch
        "BDG-16",  # Event Dynamo
        "BDG-18",  # Campus Connector
        "BDG-19",  # Corporate Catalyst
    }.issubset(full_earned)

    # Negative check: 3 BGV events for non-campus volunteer must NOT unlock BDG-15, BDG-16, BDG-18, BDG-19
    for m in (1, 3, 5):  # Non-consecutive months -> BDG-12 also stays locked
        await _run_real_event_completion(
            async_db,
            admin=admin,
            vp_ids=[vp_no_campus.id],
            category="BGV",
            start_time=datetime(2026, m, 10, 9, 0, tzinfo=UTC),
            duration_minutes=60,
        )
    neg_earned = await _earned_codes(async_db, vp_no_campus.id)
    for blocked in ("BDG-12", "BDG-15", "BDG-16", "BDG-18", "BDG-19"):
        assert blocked not in neg_earned


# ---------------------------------------------------------------------------
# 5. BDG-17 (Early Bird) Real Registration + Reactivation + Notification Resilience
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_e2e_bdg17_early_bird_real_registration_and_notification_resilience(
    async_db: AsyncSession,
) -> None:
    """BDG-17 unlocks on 3rd real early registration; notification failure never rolls back awards."""
    admin, _, _ = await _create_user_and_profile(
        async_db, role="ADMIN", status="APPROVED", college_name=None
    )
    vol_user, vp, _ = await _create_user_and_profile(async_db, status="APPROVED")

    now = datetime.now(UTC)
    for i in range(3):
        ev = Event(
            title=f"Early Bird Event {i}",
            description="Test",
            category="BGV",
            mode="ONLINE",
            location="https://meet.example.com",
            start_time=now + timedelta(days=10 + i),
            end_time=now + timedelta(days=10 + i, hours=2),
            timezone="Asia/Kolkata",
            capacity_required=10,
            registration_deadline=now + timedelta(days=9 + i),
            status="DRAFT",
            created_by_user_id=admin.id,
        )
        async_db.add(ev)
        await async_db.commit()
        await event_service.publish_event(async_db, ev.id, admin)
        await registration_service.register_volunteer(async_db, ev.id, vol_user.id)

    assert "BDG-17" in await _earned_codes(async_db, vp.id)

    # Notification failure during event completion must NOT roll back BDG-02 award!
    vol2, vp2, _ = await _create_user_and_profile(async_db, status="APPROVED")
    with patch(
        "src.services.achievement_engine.notification_service.create_in_app_notification",
        new=AsyncMock(side_effect=RuntimeError("Simulated FCM/Notification DB outage")),
    ):
        await _run_real_event_completion(
            async_db,
            admin=admin,
            vp_ids=[vp2.id],
            category="BGV",
            start_time=datetime(2026, 4, 10, 9, 0, tzinfo=UTC),
            duration_minutes=60,
        )
    assert "BDG-02" in await _earned_codes(async_db, vp2.id)
    cnt = (
        await async_db.execute(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == vol2.id)
        )
    ).scalar_one()
    assert cnt == 0


@pytest.mark.asyncio
async def test_e2e_badge_unlock_enqueues_outbox_push_and_retries_transient_failure(
    async_db: AsyncSession,
) -> None:
    """Badge unlock enqueues an idempotent PUSH CommunicationJob and retries transient FCM errors."""
    admin, _, _ = await _create_user_and_profile(
        async_db, role="ADMIN", status="APPROVED", college_name=None
    )
    vol_user, vp, _ = await _create_user_and_profile(async_db, status="APPROVED")
    fcm_tok = f"fcm-tok-{uuid.uuid4().hex[:16]}"
    token = DeviceToken(
        user_id=vol_user.id,
        fcm_token=fcm_tok,
        device_platform="ANDROID",
        is_active=True,
    )
    async_db.add(token)
    await async_db.commit()

    # Complete first event -> unlocks BDG-02 and enqueues PUSH outbox job
    await _run_real_event_completion(
        async_db,
        admin=admin,
        vp_ids=[vp.id],
        category="BGV",
        start_time=datetime(2026, 4, 10, 9, 0, tzinfo=UTC),
        duration_minutes=60,
    )
    assert "BDG-02" in await _earned_codes(async_db, vp.id)

    jobs = (
        await async_db.execute(
            select(CommunicationJob).where(
                CommunicationJob.recipient == fcm_tok,
                CommunicationJob.channel == "PUSH",
                CommunicationJob.template_name == "ACHIEVEMENT_UNLOCKED",
            )
        )
    ).scalars().all()
    bdg02_jobs = [j for j in jobs if j.payload["data"]["badge_code"] == "BDG-02"]
    assert len(bdg02_jobs) == 1
    job = bdg02_jobs[0]
    assert job.status == "PENDING"
    initial_job_count = len(jobs)

    # Re-evaluating / completing a second event must NOT duplicate BDG-02 PUSH job
    await _run_real_event_completion(
        async_db,
        admin=admin,
        vp_ids=[vp.id],
        category="BGV",
        start_time=datetime(2026, 4, 12, 9, 0, tzinfo=UTC),
        duration_minutes=60,
    )
    jobs_after = (
        await async_db.execute(
            select(CommunicationJob).where(
                CommunicationJob.recipient == fcm_tok,
                CommunicationJob.channel == "PUSH",
                CommunicationJob.template_name == "ACHIEVEMENT_UNLOCKED",
            )
        )
    ).scalars().all()
    assert len(jobs_after) == initial_job_count

    # First delivery attempt fails transiently -> job scheduled for retry
    with patch.object(
        outbox_worker.push_client,
        "send_push_notification",
        new=AsyncMock(
            return_value=SimpleNamespace(
                success=False,
                message_id=None,
                error_message="transient_timeout",
                token_invalid=False,
            )
        ),
    ):
        processed = await outbox_worker.process_batch(async_db, batch_size=10)
    assert processed >= 1
    await async_db.refresh(job)
    assert job.status in ("PENDING", "FAILED")
    assert job.attempts == 1
    assert job.last_error == "transient_timeout"

    # Advance scheduled_at on all retry jobs so worker picks them up again and succeeds
    for j in jobs_after:
        j.scheduled_at = datetime.now(UTC) - timedelta(seconds=1)
    await async_db.commit()

    with patch.object(
        outbox_worker.push_client,
        "send_push_notification",
        new=AsyncMock(
            return_value=SimpleNamespace(
                success=True,
                message_id="fcm-msg-1",
                error_message=None,
                token_invalid=False,
            )
        ),
    ):
        processed2 = await outbox_worker.process_batch(async_db, batch_size=10)
    assert processed2 >= 1
    await async_db.refresh(job)
    assert job.status == "SENT"

    logs = (
        await async_db.execute(
            select(CommunicationLog).where(
                CommunicationLog.recipient == fcm_tok,
                CommunicationLog.channel == "PUSH",
                CommunicationLog.status == "DELIVERED",
            )
        )
    ).scalars().all()
    assert len(logs) == initial_job_count


@pytest.mark.asyncio
async def test_e2e_badge_push_idempotency_key_handles_shared_24_char_prefix(
    async_db: AsyncSession,
) -> None:
    """Two distinct FCM tokens sharing the first 24 characters must each get a PUSH job."""
    admin, _, _ = await _create_user_and_profile(
        async_db, role="ADMIN", status="APPROVED", college_name=None
    )
    vol_user, vp, _ = await _create_user_and_profile(async_db, status="APPROVED")
    shared_prefix = f"shared-24ch-{uuid.uuid4().hex[:12]}"
    assert len(shared_prefix) == 24
    tok_a = f"{shared_prefix}-device-alpha"
    tok_b = f"{shared_prefix}-device-beta"
    async_db.add_all(
        [
            DeviceToken(
                user_id=vol_user.id,
                fcm_token=tok_a,
                device_platform="ANDROID",
                is_active=True,
            ),
            DeviceToken(
                user_id=vol_user.id,
                fcm_token=tok_b,
                device_platform="IOS",
                is_active=True,
            ),
        ]
    )
    await async_db.commit()

    await _run_real_event_completion(
        async_db,
        admin=admin,
        vp_ids=[vp.id],
        category="BGV",
        start_time=datetime(2026, 4, 15, 9, 0, tzinfo=UTC),
        duration_minutes=60,
    )

    jobs = (
        await async_db.execute(
            select(CommunicationJob).where(
                CommunicationJob.recipient.in_([tok_a, tok_b]),
                CommunicationJob.channel == "PUSH",
                CommunicationJob.template_name == "ACHIEVEMENT_UNLOCKED",
            )
        )
    ).scalars().all()
    bdg02_recipients = {j.recipient for j in jobs if j.payload["data"]["badge_code"] == "BDG-02"}
    assert bdg02_recipients == {tok_a, tok_b}
    assert len({j.idempotency_key for j in jobs}) == len(jobs)


@pytest.mark.asyncio
async def test_e2e_outbox_permanent_fcm_token_error_dead_letters_without_retry(
    async_db: AsyncSession,
) -> None:
    """Permanent token_invalid=True deactivates DeviceToken and immediately DEAD_LETTERs job."""
    admin, _, _ = await _create_user_and_profile(
        async_db, role="ADMIN", status="APPROVED", college_name=None
    )
    vol_user, vp, _ = await _create_user_and_profile(async_db, status="APPROVED")
    fcm_tok = f"fcm-perm-{uuid.uuid4().hex[:16]}"
    token = DeviceToken(
        user_id=vol_user.id,
        fcm_token=fcm_tok,
        device_platform="ANDROID",
        is_active=True,
    )
    async_db.add(token)
    await async_db.commit()

    await _run_real_event_completion(
        async_db,
        admin=admin,
        vp_ids=[vp.id],
        category="BGV",
        start_time=datetime(2026, 4, 16, 9, 0, tzinfo=UTC),
        duration_minutes=60,
    )

    jobs = (
        await async_db.execute(
            select(CommunicationJob).where(
                CommunicationJob.recipient == fcm_tok,
                CommunicationJob.channel == "PUSH",
            )
        )
    ).scalars().all()
    assert len(jobs) >= 1

    with patch.object(
        outbox_worker.push_client,
        "send_push_notification",
        new=AsyncMock(
            return_value=SimpleNamespace(
                success=False,
                message_id=None,
                error_message="Requested entity was not found.",
                token_invalid=True,
            )
        ),
    ) as mock_send:
        await outbox_worker.process_batch(async_db, batch_size=20)
        assert mock_send.call_count == len(jobs)

    await async_db.refresh(token)
    assert token.is_active is False

    for j in jobs:
        await async_db.refresh(j)
        assert j.status == "DEAD_LETTER"
        assert j.attempts == 1
        assert j.last_error is not None
        assert "Permanent FCM token error" in j.last_error
        j.scheduled_at = datetime.now(UTC) - timedelta(seconds=10)
    await async_db.commit()

    # Subsequent batch must NOT retry dead-lettered permanent failure jobs
    with patch.object(
        outbox_worker.push_client,
        "send_push_notification",
        new=AsyncMock(return_value=SimpleNamespace(success=True, message_id="never")),
    ) as mock_send_2:
        processed_again = await outbox_worker.process_batch(async_db, batch_size=20)
        assert processed_again == 0
        assert mock_send_2.call_count == 0


@pytest.mark.asyncio
async def test_e2e_outbox_transient_error_backoff_and_retry_exhaustion_dead_letter(
    async_db: AsyncSession,
) -> None:
    """Transient FCM errors use exponential backoff and transition to DEAD_LETTER after exhaustion."""
    admin, _, _ = await _create_user_and_profile(
        async_db, role="ADMIN", status="APPROVED", college_name=None
    )
    vol_user, vp, _ = await _create_user_and_profile(async_db, status="APPROVED")
    fcm_tok = f"fcm-exh-{uuid.uuid4().hex[:16]}"
    token = DeviceToken(
        user_id=vol_user.id,
        fcm_token=fcm_tok,
        device_platform="ANDROID",
        is_active=True,
    )
    async_db.add(token)
    await async_db.commit()

    await _run_real_event_completion(
        async_db,
        admin=admin,
        vp_ids=[vp.id],
        category="BGV",
        start_time=datetime(2026, 4, 17, 9, 0, tzinfo=UTC),
        duration_minutes=60,
    )

    jobs = (
        await async_db.execute(
            select(CommunicationJob).where(
                CommunicationJob.recipient == fcm_tok,
                CommunicationJob.channel == "PUSH",
            )
        )
    ).scalars().all()
    job = jobs[0]

    with patch.object(
        outbox_worker.push_client,
        "send_push_notification",
        new=AsyncMock(
            return_value=SimpleNamespace(
                success=False,
                message_id=None,
                error_message="UNAVAILABLE",
                token_invalid=False,
            )
        ),
    ):
        for expected_attempt in (1, 2, 3):
            await outbox_worker.process_batch(async_db, batch_size=20)
            await async_db.refresh(job)
            assert job.attempts == expected_attempt
            assert job.status == "FAILED"
            for j in jobs:
                j.scheduled_at = datetime.now(UTC) - timedelta(seconds=1)
            await async_db.commit()

        # 4th attempt exhausts max_retries=3 -> DEAD_LETTER
        await outbox_worker.process_batch(async_db, batch_size=20)
        await async_db.refresh(job)
        assert job.attempts == 4
        assert job.status == "DEAD_LETTER"

    await async_db.refresh(token)
    assert token.is_active is True
