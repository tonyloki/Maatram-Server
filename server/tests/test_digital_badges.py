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
