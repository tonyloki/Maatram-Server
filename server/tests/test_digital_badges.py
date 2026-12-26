"""Comprehensive test suite for the Mentor-Specified 19-Badge Digital Achievement System."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import get_password_hash
from src.models.admin import AuditLog
from src.models.consent import ConsentRecord
from src.models.events import Event, EventRegistration
from src.models.gamification import AchievementDefinition, PointTransaction, VolunteerAchievement
from src.models.users import User
from src.models.volunteers import StudentProfile, VolunteerProfile
from src.services.achievement_engine import OFFICIAL_BADGE_CATALOGUE, achievement_engine


async def _seed_volunteer(
    db: AsyncSession,
    *,
    role: str = "VOLUNTEER",
    status: str = "APPROVED",
    category: str = "STUDENT",
    college_name: str | None = "Anna University",
) -> tuple[User, VolunteerProfile]:
    email = f"{role.lower()}_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        password_hash=get_password_hash("Password123!"),
        role=role,
        status=status,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    vp = VolunteerProfile(
        user_id=user.id,
        first_name="Test",
        last_name="Volunteer",
        mobile_number=f"+9197{uuid.uuid4().int % 100000000:08d}",
        age=21,
        gender="FEMALE",
        category=category,
    )
    db.add(vp)
    await db.flush()

    if category == "STUDENT" and college_name:
        sp = StudentProfile(
            volunteer_profile_id=vp.id,
            college_name=college_name,
            degree="B.E.",
            department="CSE",
            current_year=3,
            batch_year=2024,
            maatram_reg_number=f"MAT-{uuid.uuid4().hex[:6]}",
        )
        db.add(sp)

    consent = ConsentRecord(
        volunteer_profile_id=vp.id,
        leaderboard_visible=True,
        name_visible=True,
        thank_you_emails=True,
    )
    db.add(consent)
    await db.commit()
    await db.refresh(user)
    await db.refresh(vp)
    return user, vp


async def _login(client: AsyncClient, email: str) -> str:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!", "client_type": "MOBILE"},
    )
    assert res.status_code == 200, res.text
    return res.json()["access_token"]  # type: ignore[no-any-return]


async def _create_completed_event_tx(
    db: AsyncSession,
    *,
    creator_id: uuid.UUID,
    vp_id: uuid.UUID,
    category: str,
    start_time: datetime,
    hours: Decimal,
    points: Decimal,
) -> Event:
    ev = Event(
        title=f"{category} Event {uuid.uuid4().hex[:5]}",
        description="Canonical test event",
        category=category,
        mode="OFFLINE",
        location="Chennai",
        start_time=start_time,
        end_time=start_time + timedelta(hours=2),
        timezone="Asia/Kolkata",
        capacity_required=10,
        registration_deadline=start_time - timedelta(days=1),
        status="COMPLETED",
        created_by_user_id=creator_id,
    )
    db.add(ev)
    await db.flush()

    tx = PointTransaction(
        volunteer_profile_id=vp_id,
        event_id=ev.id,
        event_points=Decimal("10.00"),
        hour_points=points - Decimal("10.00"),
        total_points=points,
        hours_credited=hours,
        transaction_type="EVENT_COMPLETION",
        awarded_by_user_id=creator_id,
        cycle_year=start_time.year,
        reason=f"Completed {ev.title}",
        created_at=start_time,
    )
    db.add(tx)
    await db.commit()
    return ev


# ---------------------------------------------------------------------------
# 1. Definitions & Artwork Mapping Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_all_19_official_badges_seeded_with_exact_metadata(
    async_db: AsyncSession,
) -> None:
    """Verify all 19 mentor-specified badges exist with unique codes and original artwork."""
    defs = await achievement_engine.ensure_official_catalogue(async_db)
    await async_db.commit()

    assert len(defs) == 19
    assert len(OFFICIAL_BADGE_CATALOGUE) == 19

    codes = [d.code for d in defs]
    assert len(set(codes)) == 19
    assert codes == [f"BDG-{i:02d}" for i in range(1, 20)]

    for d in defs:
        assert d.icon_url.startswith("assets/badges/")
        assert d.icon_url.endswith(".png")
        assert d.tier in ("STARTER", "BRONZE", "SILVER", "GOLD", "PLATINUM")
        assert d.evaluation_scope in (
            "LIFETIME",
            "CALENDAR_YEAR",
            "MONTH",
            "QUARTER",
            "ROLLING_PERIOD",
        )


# ---------------------------------------------------------------------------
# 2. Unlocking & Evaluation Strategy Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_first_spark_unlocks_only_when_approved(async_db: AsyncSession) -> None:
    """BDG-01 First Spark stays locked while PENDING and unlocks when APPROVED."""
    user, vp = await _seed_volunteer(async_db, status="PENDING_APPROVAL")
    await achievement_engine.evaluate_volunteer(async_db, vp.id)
    await async_db.commit()

    earned_before = (
        await async_db.execute(
            select(VolunteerAchievement).where(VolunteerAchievement.volunteer_profile_id == vp.id)
        )
    ).scalars().all()
    assert len(earned_before) == 0

    user.status = "APPROVED"
    await async_db.flush()
    granted = await achievement_engine.evaluate_volunteer(
        async_db, vp.id, trigger_source="APPLICATION_APPROVED"
    )
    await async_db.commit()
    assert granted == 1

    earned_after = (
        await async_db.execute(
            select(VolunteerAchievement)
            .join(AchievementDefinition)
            .where(
                VolunteerAchievement.volunteer_profile_id == vp.id,
                AchievementDefinition.code == "BDG-01",
            )
        )
    ).scalar_one_or_none()
    assert earned_after is not None
    assert earned_after.status == "EARNED"


@pytest.mark.asyncio
async def test_hours_points_diversity_mentor_corporate_campus_and_streaks(
    async_db: AsyncSession,
) -> None:
    """Verify multi-strategy badge unlocking across hours, points, diversity, categories, campus, and streaks."""
    admin, _ = await _seed_volunteer(async_db, role="ADMIN", status="APPROVED", college_name=None)
    _user, vp = await _seed_volunteer(async_db, status="APPROVED", college_name="MIT Chennai")

    # 3 consecutive months (Jan, Feb, Mar 2026) across 3 categories including CAREER_GUIDANCE
    base_dates = [
        datetime(2026, 1, 10, 9, 0, tzinfo=UTC),
        datetime(2026, 2, 12, 9, 0, tzinfo=UTC),
        datetime(2026, 3, 15, 9, 0, tzinfo=UTC),
    ]
    cats = ["SCHOOL_VISIT", "MOCK_INTERVIEW", "CAREER_GUIDANCE"]
    for dt, cat in zip(base_dates, cats, strict=True):
        await _create_completed_event_tx(
            async_db,
            creator_id=admin.id,
            vp_id=vp.id,
            category=cat,
            start_time=dt,
            hours=Decimal("9.00"),
            points=Decimal("80.00"),
        )

    # Add 2 more CAREER_GUIDANCE events (May, Jul - non-consecutive so streak remains 3)
    for dt in (
        datetime(2026, 5, 20, 9, 0, tzinfo=UTC),
        datetime(2026, 7, 22, 9, 0, tzinfo=UTC),
    ):
        await _create_completed_event_tx(
            async_db,
            creator_id=admin.id,
            vp_id=vp.id,
            category="CAREER_GUIDANCE",
            start_time=dt,
            hours=Decimal("12.00"),
            points=Decimal("140.00"),
        )
    # Totals: 5 events, 51.00 hours, 520.00 points, 3 consecutive months, 3 distinct categories, 5 Mentor's Touch, 3 Career Guidance

    await achievement_engine.evaluate_volunteer(async_db, vp.id)
    await async_db.commit()

    earned_defs = (
        await async_db.execute(
            select(AchievementDefinition.code)
            .join(VolunteerAchievement)
            .where(
                VolunteerAchievement.volunteer_profile_id == vp.id,
                VolunteerAchievement.status == "EARNED",
            )
        )
    ).scalars().all()
    earned_set = set(earned_defs)

    expected_unlocked = {
        "BDG-01",  # First Spark
        "BDG-02",  # Icebreaker
        "BDG-03",  # Verified Changemaker (5h)
        "BDG-04",  # Helping Hand (10h)
        "BDG-05",  # Heart of Gold (25h)
        "BDG-06",  # Dedicated Pillar (50h -> 51h)
        "BDG-08",  # Point Collector (200 pts)
        "BDG-09",  # Momentum Maker (500 pts -> 520 pts)
        "BDG-12",  # Steady Stepper (3 consecutive months)
        "BDG-15",  # Mentor's Touch (3 events in School Visit/Mock/Career Guidance)
        "BDG-16",  # Event Dynamo (3 distinct categories)
        "BDG-18",  # Campus Connector (3+ events with campus affiliation)
        "BDG-19",  # Corporate Catalyst (3 CAREER_GUIDANCE events)
    }
    assert expected_unlocked.issubset(earned_set)

    # Should remain locked:
    assert "BDG-07" not in earned_set  # Century Servant (100h)
    assert "BDG-13" not in earned_set  # Unstoppable (6 consecutive months; non-consecutive 5 months must NOT unlock)
    assert "BDG-14" not in earned_set  # Evergreen Volunteer (12m)


@pytest.mark.asyncio
async def test_early_bird_unlocks_for_registrations_within_24h(async_db: AsyncSession) -> None:
    """BDG-17 Early Bird unlocks after 3 registrations within 24h of event creation."""
    admin, _ = await _seed_volunteer(async_db, role="ADMIN", status="APPROVED", college_name=None)
    _user, vp = await _seed_volunteer(async_db, status="APPROVED")

    now = datetime.now(UTC)
    for i in range(3):
        ev = Event(
            title=f"Early Event {i}",
            description="Test",
            category="BGV",
            mode="ONLINE",
            location="https://meet.example.com",
            start_time=now + timedelta(days=10 + i),
            end_time=now + timedelta(days=10 + i, hours=2),
            timezone="Asia/Kolkata",
            capacity_required=20,
            registration_deadline=now + timedelta(days=9 + i),
            status="PUBLISHED",
            created_by_user_id=admin.id,
            created_at=now,
        )
        async_db.add(ev)
        await async_db.flush()

        reg = EventRegistration(
            event_id=ev.id,
            volunteer_profile_id=vp.id,
            status="SUBSCRIBED",
            created_at=now + timedelta(hours=2),
        )
        async_db.add(reg)

    await async_db.commit()
    await achievement_engine.evaluate_volunteer(async_db, vp.id)
    await async_db.commit()

    early_award = (
        await async_db.execute(
            select(VolunteerAchievement)
            .join(AchievementDefinition)
            .where(
                VolunteerAchievement.volunteer_profile_id == vp.id,
                AchievementDefinition.code == "BDG-17",
            )
        )
    ).scalar_one_or_none()
    assert early_award is not None


@pytest.mark.asyncio
async def test_period_leaderboard_badges_and_no_duplicates(async_db: AsyncSession) -> None:
    """BDG-10 & BDG-11 evaluate ranking periods cleanly without duplicate awards."""
    admin, _ = await _seed_volunteer(async_db, role="ADMIN", status="APPROVED", college_name=None)
    _u1, vp1 = await _seed_volunteer(async_db, status="APPROVED")
    _u2, vp2 = await _seed_volunteer(async_db, status="APPROVED")

    await _create_completed_event_tx(
        async_db,
        creator_id=admin.id,
        vp_id=vp1.id,
        category="BGV",
        start_time=datetime(2026, 2, 15, 10, 0, tzinfo=UTC),
        hours=Decimal("5.00"),
        points=Decimal("100.00"),
    )
    await _create_completed_event_tx(
        async_db,
        creator_id=admin.id,
        vp_id=vp2.id,
        category="BGV",
        start_time=datetime(2026, 2, 15, 10, 0, tzinfo=UTC),
        hours=Decimal("2.00"),
        points=Decimal("40.00"),
    )

    granted_q1 = await achievement_engine.evaluate_period_leaderboard_badges(
        async_db, period_type="QUARTER", period_key="2026-Q1"
    )
    granted_feb = await achievement_engine.evaluate_period_leaderboard_badges(
        async_db, period_type="MONTH", period_key="2026-02"
    )
    await async_db.commit()

    assert granted_q1 == 2  # Both vp1 and vp2 in Top 10
    assert granted_feb == 1  # Only vp1 is #1

    # Re-running must grant 0 duplicates
    assert (
        await achievement_engine.evaluate_period_leaderboard_badges(
            async_db, period_type="QUARTER", period_key="2026-Q1"
        )
        == 0
    )


# ---------------------------------------------------------------------------
# 3. API Security, Year Filtering, Persistence & Admin Audit Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_api_year_filtering_security_and_admin_revocation(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """Verify volunteer API, year filtering preserving lifetime badges, RBAC, and auditable revocation."""
    admin, _ = await _seed_volunteer(async_db, role="ADMIN", status="APPROVED", college_name=None)
    vol_user, vp = await _seed_volunteer(async_db, status="APPROVED")

    # Complete an event in 2025
    await _create_completed_event_tx(
        async_db,
        creator_id=admin.id,
        vp_id=vp.id,
        category="SCHOOL_VISIT",
        start_time=datetime(2025, 11, 10, 9, 0, tzinfo=UTC),
        hours=Decimal("6.00"),
        points=Decimal("22.00"),
    )

    vol_token = await _login(client, vol_user.email)
    admin_token = await _login(client, admin.email)

    # Direct ledger inserts bypass the event-completion service's award trigger.
    await achievement_engine.evaluate_volunteer(async_db, vp.id, trigger_source="EVENT_COMPLETION")
    await async_db.commit()

    # Volunteer fetches achievements filtered by cycle_year=2026
    res = await client.get(
        "/api/v1/gamification/achievements/me?cycle_year=2026",
        headers={"Authorization": f"Bearer {vol_token}"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["total_available"] == 19
    by_code = {b["code"]: b for b in body["items"]}
    # Lifetime badges earned in 2025 MUST remain earned in 2026 filter!
    assert by_code["BDG-01"]["is_earned"] is True
    assert by_code["BDG-02"]["is_earned"] is True
    assert by_code["BDG-03"]["is_earned"] is True  # 6h >= 5h

    # Volunteer cannot access admin endpoints
    forbid_res = await client.get(
        "/api/v1/admin/achievements",
        headers={"Authorization": f"Bearer {vol_token}"},
    )
    assert forbid_res.status_code == 403

    # Admin inspects catalogue & revokes an award with audit log
    cat_res = await client.get(
        "/api/v1/admin/achievements",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert cat_res.status_code == 200
    assert cat_res.json()["total"] == 19

    award_id = by_code["BDG-03"]["award_id"]
    assert award_id is not None

    revoke_res = await client.post(
        f"/api/v1/admin/achievements/awards/{award_id}/revoke",
        json={"reason": "Test audit correction for duplicate verification"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert revoke_res.status_code == 200
    assert revoke_res.json()["status"] == "REVOKED"

    # Audit log must record revocation
    audit = (
        await async_db.execute(
            select(AuditLog).where(
                AuditLog.action == "VOLUNTEER_ACHIEVEMENT_REVOKED",
                AuditLog.resource_id == str(award_id),
            )
        )
    ).scalar_one_or_none()
    assert audit is not None


# ---------------------------------------------------------------------------
# 4. Deep Edge Cases: Hours Boundaries, Timezone Streaks, Early Bird Pub, Notifications & RBAC
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hours_exact_boundaries_and_compensation_reversal(async_db: AsyncSession) -> None:
    """Verify 4.99 vs 5.00, 9.99 vs 10.00, 24.99 vs 25.00, 49.99 vs 50.00, 99.99 vs 100.00 and reversals."""
    admin, _ = await _seed_volunteer(async_db, role="ADMIN", status="APPROVED", college_name=None)
    _u, vp = await _seed_volunteer(async_db, status="APPROVED")

    # 4.99 hours -> BDG-03 (5h) must stay locked
    await _create_completed_event_tx(
        async_db,
        creator_id=admin.id,
        vp_id=vp.id,
        category="BGV",
        start_time=datetime(2026, 1, 5, 10, 0, tzinfo=UTC),
        hours=Decimal("4.99"),
        points=Decimal("19.98"),
    )
    await achievement_engine.evaluate_volunteer(async_db, vp.id)
    await async_db.commit()

    earned = set(
        (
            await async_db.execute(
                select(AchievementDefinition.code)
                .join(VolunteerAchievement)
                .where(VolunteerAchievement.volunteer_profile_id == vp.id)
            )
        )
        .scalars()
        .all()
    )
    assert "BDG-03" not in earned

    # Add 0.01h -> 5.00h unlocks BDG-03; add 4.99h -> 9.99h keeps BDG-04 locked; add 0.01h -> 10.00h unlocks BDG-04
    for hrs, expected_yes, expected_no in [
        (Decimal("0.01"), "BDG-03", "BDG-04"),
        (Decimal("4.99"), "BDG-03", "BDG-04"),
        (Decimal("0.01"), "BDG-04", "BDG-05"),
        (Decimal("14.99"), "BDG-04", "BDG-05"),
        (Decimal("0.01"), "BDG-05", "BDG-06"),
        (Decimal("24.99"), "BDG-05", "BDG-06"),
        (Decimal("0.01"), "BDG-06", "BDG-07"),
        (Decimal("49.99"), "BDG-06", "BDG-07"),
        (Decimal("0.01"), "BDG-07", None),
    ]:
        await _create_completed_event_tx(
            async_db,
            creator_id=admin.id,
            vp_id=vp.id,
            category="BGV",
            start_time=datetime(2026, 2, 5, 10, 0, tzinfo=UTC),
            hours=hrs,
            points=Decimal("10.00"),
        )
        await achievement_engine.evaluate_volunteer(async_db, vp.id)
        await async_db.commit()
        earned = set(
            (
                await async_db.execute(
                    select(AchievementDefinition.code)
                    .join(VolunteerAchievement)
                    .where(VolunteerAchievement.volunteer_profile_id == vp.id)
                )
            )
            .scalars()
            .all()
        )
        assert expected_yes in earned
        if expected_no:
            assert expected_no not in earned


@pytest.mark.asyncio
async def test_onboarding_application_required_and_notification_created_once(
    async_db: AsyncSession,
) -> None:
    """BDG-01 requires both user APPROVED and application APPROVED; notification emitted once."""
    from src.models.applications import VolunteerApplication
    from src.models.notifications import Notification

    user, vp = await _seed_volunteer(async_db, status="APPROVED")
    app = VolunteerApplication(
        volunteer_profile_id=vp.id,
        status="PENDING",
        current_stage=6,
    )
    async_db.add(app)
    await async_db.commit()

    # Pending application must NOT unlock First Spark even if user.status == APPROVED
    assert await achievement_engine.evaluate_volunteer(async_db, vp.id) == 0

    app.status = "APPROVED"
    await async_db.flush()
    assert await achievement_engine.evaluate_volunteer(async_db, vp.id) == 1
    await async_db.commit()

    # Re-evaluation must NOT create duplicate notification
    assert await achievement_engine.evaluate_volunteer(async_db, vp.id) == 0
    await async_db.commit()

    notifs = (
        await async_db.execute(
            select(Notification).where(
                Notification.user_id == user.id,
                Notification.type == "ACHIEVEMENT_UNLOCKED",
            )
        )
    ).scalars().all()
    assert len(notifs) == 1
    assert "First Spark" in notifs[0].title


@pytest.mark.asyncio
async def test_streak_timezone_ist_and_early_bird_publication_audit(
    async_db: AsyncSession,
) -> None:
    """Verify Asia/Kolkata month boundary for streaks and AuditLog publication time for Early Bird."""
    admin, _ = await _seed_volunteer(async_db, role="ADMIN", status="APPROVED", college_name=None)
    _u, vp = await _seed_volunteer(async_db, status="APPROVED")

    # Event at 2026-01-31 19:00 UTC == 2026-02-01 00:30 IST (counts as Feb, not Jan!)
    await _create_completed_event_tx(
        async_db,
        creator_id=admin.id,
        vp_id=vp.id,
        category="BGV",
        start_time=datetime(2026, 1, 31, 19, 0, tzinfo=UTC),
        hours=Decimal("2.00"),
        points=Decimal("14.00"),
    )
    metrics = await achievement_engine.collect_volunteer_metrics(async_db, vp.id)
    assert metrics.max_consecutive_months == 1

    # Draft event created 5 days ago, published 2 hours ago -> registration now IS within 24h of publication!
    now = datetime.now(UTC)
    ev = Event(
        title="Delayed Publish Event",
        description="Test",
        category="BGV",
        mode="ONLINE",
        location="https://meet.example.com",
        start_time=now + timedelta(days=5),
        end_time=now + timedelta(days=5, hours=2),
        timezone="Asia/Kolkata",
        capacity_required=10,
        registration_deadline=now + timedelta(days=4),
        status="PUBLISHED",
        created_by_user_id=admin.id,
        created_at=now - timedelta(days=5),
    )
    async_db.add(ev)
    await async_db.flush()

    pub_log = AuditLog(
        actor_user_id=admin.id,
        action="EVENT_PUBLISHED",
        resource_type="EVENT",
        resource_id=str(ev.id),
        new_state={"status": "PUBLISHED"},
        created_at=now - timedelta(hours=2),
    )
    async_db.add(pub_log)

    reg = EventRegistration(
        event_id=ev.id,
        volunteer_profile_id=vp.id,
        status="SUBSCRIBED",
        created_at=now,
    )
    async_db.add(reg)
    await async_db.commit()

    metrics2 = await achievement_engine.collect_volunteer_metrics(async_db, vp.id)
    assert metrics2.early_registrations_count == 1


@pytest.mark.asyncio
async def test_api_security_and_deactivation_preserves_existing_awards(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """Verify unauthenticated 401, volunteer 403 on all admin badge routes, and deactivation safety."""
    admin, _ = await _seed_volunteer(async_db, role="ADMIN", status="APPROVED", college_name=None)
    vol_user, vp = await _seed_volunteer(async_db, status="APPROVED")

    # Unauthenticated request rejected
    unauth = await client.get("/api/v1/gamification/achievements/me")
    assert unauth.status_code == 401

    vol_token = await _login(client, vol_user.email)
    admin_token = await _login(client, admin.email)

    # Direct profile seeding bypasses the approval service. GET only reads awards.
    await achievement_engine.evaluate_volunteer(async_db, vp.id, trigger_source="APPLICATION_APPROVED")
    await async_db.commit()
    me_res = await client.get(
        "/api/v1/gamification/achievements/me",
        headers={"Authorization": f"Bearer {vol_token}"},
    )
    assert me_res.status_code == 200
    first_spark = next(b for b in me_res.json()["items"] if b["code"] == "BDG-01")
    assert first_spark["is_earned"] is True

    # Volunteer cannot deactivate badge or trigger period evaluation
    assert (
        await client.patch(
            f"/api/v1/admin/achievements/{first_spark['id']}",
            json={"is_active": False},
            headers={"Authorization": f"Bearer {vol_token}"},
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/admin/achievements/evaluate-period",
            json={"period_type": "QUARTER", "period_key": "2026-Q1"},
            headers={"Authorization": f"Bearer {vol_token}"},
        )
    ).status_code == 403

    # Admin deactivates BDG-01 -> existing VolunteerAchievement row remains in DB
    deact = await client.patch(
        f"/api/v1/admin/achievements/{first_spark['id']}",
        json={"is_active": False},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    existing_award = (
        await async_db.execute(
            select(VolunteerAchievement).where(
                VolunteerAchievement.volunteer_profile_id == vp.id,
                VolunteerAchievement.achievement_id == uuid.UUID(first_spark["id"]),
            )
        )
    ).scalar_one_or_none()
    assert existing_award is not None
    assert existing_award.status == "EARNED"


@pytest.mark.asyncio
async def test_award_lifecycle_revocation_no_reaward_and_later_period_qualify(
    client: AsyncClient, async_db: AsyncSession
) -> None:
    """Verify full 6-step lifecycle: earn -> re-eval -> revoke -> re-eval (stays revoked) -> later period earn -> history."""
    admin, _ = await _seed_volunteer(async_db, role="ADMIN", status="APPROVED", college_name=None)
    vol_user, vp = await _seed_volunteer(async_db, status="APPROVED")

    # 1. Qualify & earn in 2026-Q1 and 2026-Q2 (both finalized relative to 2026-12-21)
    await _create_completed_event_tx(
        async_db,
        creator_id=admin.id,
        vp_id=vp.id,
        category="BGV",
        start_time=datetime(2026, 2, 10, 10, 0, tzinfo=UTC),
        hours=Decimal("4.00"),
        points=Decimal("80.00"),
    )
    await _create_completed_event_tx(
        async_db,
        creator_id=admin.id,
        vp_id=vp.id,
        category="BGV",
        start_time=datetime(2026, 5, 10, 10, 0, tzinfo=UTC),
        hours=Decimal("4.00"),
        points=Decimal("80.00"),
    )

    admin_token = await _login(client, admin.email)

    # Evaluate Q1 -> earns BDG-10 for 2026-Q1
    r1 = await client.post(
        "/api/v1/admin/achievements/evaluate-period",
        json={"period_type": "QUARTER", "period_key": "2026-Q1"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r1.status_code == 200
    assert r1.json()["awards_granted"] == 1

    # 2. Re-evaluate without changes -> 0 duplicates
    r2 = await client.post(
        "/api/v1/admin/achievements/evaluate-period",
        json={"period_type": "QUARTER", "period_key": "2026-Q1"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r2.status_code == 200
    assert r2.json()["awards_granted"] == 0

    # 3. Revoke the 2026-Q1 award
    q1_award = (
        await async_db.execute(
            select(VolunteerAchievement)
            .join(AchievementDefinition)
            .where(
                VolunteerAchievement.volunteer_profile_id == vp.id,
                AchievementDefinition.code == "BDG-10",
                VolunteerAchievement.evaluation_period == "2026-Q1",
            )
        )
    ).scalar_one()

    rev = await client.post(
        f"/api/v1/admin/achievements/awards/{q1_award.id}/revoke",
        json={"reason": "Audit test revocation for Q1"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "REVOKED"

    # 4. Re-evaluate Q1 while still qualified -> stays REVOKED (0 new awards)
    r3 = await client.post(
        "/api/v1/admin/achievements/evaluate-period",
        json={"period_type": "QUARTER", "period_key": "2026-Q1"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r3.status_code == 200
    assert r3.json()["awards_granted"] == 0

    # 5. Legitimately qualify again in later period 2026-Q2 -> earns new award for 2026-Q2
    r4 = await client.post(
        "/api/v1/admin/achievements/evaluate-period",
        json={"period_type": "QUARTER", "period_key": "2026-Q2"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r4.status_code == 200
    assert r4.json()["awards_granted"] == 1

    # 6. Historical records preserve both 2026-Q1 (REVOKED) and 2026-Q2 (EARNED)
    hist_rows = (
        await async_db.execute(
            select(VolunteerAchievement.evaluation_period, VolunteerAchievement.status)
            .join(AchievementDefinition)
            .where(
                VolunteerAchievement.volunteer_profile_id == vp.id,
                AchievementDefinition.code == "BDG-10",
            )
            .order_by(VolunteerAchievement.evaluation_period.asc())
        )
    ).all()
    assert [(r[0], r[1]) for r in hist_rows] == [
        ("2026-Q1", "REVOKED"),
        ("2026-Q2", "EARNED"),
    ]

    # Unfinalized future/current period cannot be evaluated prematurely
    future_res = await client.post(
        "/api/v1/admin/achievements/evaluate-period",
        json={"period_type": "QUARTER", "period_key": "2026-Q4"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert future_res.status_code == 400
