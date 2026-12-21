"""Tests for Automated Monthly (BDG-11) & Quarterly (BDG-10) Badge Evaluation Scheduler."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security import get_password_hash
from src.models.admin import AuditLog
from src.models.gamification import (
    AchievementDefinition,
    PointTransaction,
    VolunteerAchievement,
)
from src.models.users import User
from src.models.volunteers import VolunteerProfile
from src.services.achievement_engine import _get_tz, achievement_engine
from src.workers.badge_scheduler import BadgePeriodScheduler, get_previous_finalized_periods


async def _seed_volunteer_with_points(
    db: AsyncSession, *, points: Decimal, created_at: datetime
) -> VolunteerProfile:
    user = User(
        email=f"sched_{uuid.uuid4().hex[:8]}@example.com",
        password_hash=get_password_hash("Password123!"),
        role="VOLUNTEER",
        status="APPROVED",
        is_active=True,
    )
    db.add(user)
    await db.flush()
    vp = VolunteerProfile(
        user_id=user.id,
        first_name="Sched",
        last_name="Tester",
        mobile_number=f"+9195{uuid.uuid4().int % 100000000:08d}",
        age=22,
        gender="FEMALE",
        category="STUDENT",
    )
    db.add(vp)
    await db.flush()
    tx = PointTransaction(
        volunteer_profile_id=vp.id,
        event_id=None,
        event_points=Decimal("0.00"),
        hour_points=points,
        total_points=points,
        hours_credited=Decimal("0.00"),
        transaction_type="MANUAL_ADJUSTMENT",
        reason="Scheduler test points",
        cycle_year=created_at.year,
        created_at=created_at,
    )
    db.add(tx)
    await db.commit()
    return vp


def test_get_previous_finalized_periods_ist_boundaries() -> None:
    """Verify Asia/Kolkata month/quarter boundary calculation across year & quarter rollovers."""
    ist = _get_tz("Asia/Kolkata")
    # 2026-04-01 00:00:01 IST -> previous month is 2026-03, previous quarter is 2026-Q1
    t1 = datetime(2026, 4, 1, 0, 0, 1, tzinfo=ist).astimezone(UTC)
    assert get_previous_finalized_periods(t1) == [("MONTH", "2026-03"), ("QUARTER", "2026-Q1")]

    # 2026-03-31 23:59:59 IST -> previous month is 2026-02, previous quarter is 2025-Q4
    t2 = datetime(2026, 3, 31, 23, 59, 59, tzinfo=ist).astimezone(UTC)
    assert get_previous_finalized_periods(t2) == [("MONTH", "2026-02"), ("QUARTER", "2025-Q4")]


@pytest.mark.asyncio
async def test_scheduler_monthly_quarterly_and_duplicate_prevention(
    async_db: AsyncSession,
) -> None:
    """Scheduler awards BDG-11/BDG-10 once for finalized periods and skips subsequent ticks."""
    await achievement_engine.ensure_official_catalogue(async_db)
    await async_db.commit()

    ist = _get_tz("Asia/Kolkata")
    # Points earned inside 2026-03 / 2026-Q1 IST
    vp = await _seed_volunteer_with_points(
        async_db,
        points=Decimal("300.00"),
        created_at=datetime(2026, 3, 20, 10, 0, tzinfo=ist).astimezone(UTC),
    )

    scheduler = BadgePeriodScheduler()
    run_at = datetime(2026, 4, 1, 0, 5, tzinfo=ist).astimezone(UTC)

    res1 = await scheduler.run_pending_evaluations(async_db, now_utc=run_at)
    assert len(res1) == 2
    assert {r["period_key"] for r in res1} == {"2026-03", "2026-Q1"}
    assert all(r["status"] == "COMPLETED" for r in res1)

    awards = (
        await async_db.execute(
            select(VolunteerAchievement, AchievementDefinition.code)
            .join(AchievementDefinition, AchievementDefinition.id == VolunteerAchievement.achievement_id)
            .where(VolunteerAchievement.volunteer_profile_id == vp.id)
        )
    ).all()
    assert {(code, va.evaluation_period) for va, code in awards} == {
        ("BDG-11", "2026-03"),
        ("BDG-10", "2026-Q1"),
    }

    # Second tick at same/later time must skip already completed periods
    res2 = await scheduler.run_pending_evaluations(
        async_db, now_utc=run_at + timedelta(minutes=5)
    )
    assert res2 == []


@pytest.mark.asyncio
async def test_scheduler_advisory_lock_skips_concurrent_worker(async_db: AsyncSession) -> None:
    """When advisory lock is held by another worker, scheduler skips tick cleanly."""
    scheduler = BadgePeriodScheduler()
    with patch.object(scheduler, "_try_acquire_lock", new=AsyncMock(return_value=False)):
        res = await scheduler.run_pending_evaluations(async_db)
    assert res == []


@pytest.mark.asyncio
async def test_scheduler_failure_records_error_and_retries_safely(
    async_db: AsyncSession,
) -> None:
    """Failed evaluation logs BADGE_PERIOD_SCHEDULER_ERROR and retries on next tick."""
    await achievement_engine.ensure_official_catalogue(async_db)
    await async_db.commit()

    ist = _get_tz("Asia/Kolkata")
    await _seed_volunteer_with_points(
        async_db,
        points=Decimal("150.00"),
        created_at=datetime(2026, 5, 15, 12, 0, tzinfo=ist).astimezone(UTC),
    )

    scheduler = BadgePeriodScheduler()
    run_at = datetime(2026, 6, 1, 0, 10, tzinfo=ist).astimezone(UTC)

    with patch.object(
        achievement_engine,
        "evaluate_period_leaderboard_badges",
        new=AsyncMock(side_effect=RuntimeError("Simulated DB transient error")),
    ):
        fail_res = await scheduler.run_pending_evaluations(async_db, now_utc=run_at)
    assert any(r["status"] == "FAILED" for r in fail_res)

    err_count = (
        await async_db.execute(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "BADGE_PERIOD_SCHEDULER_ERROR")
        )
    ).scalar_one()
    assert err_count >= 1

    # Next tick succeeds without duplicate errors
    ok_res = await scheduler.run_pending_evaluations(
        async_db, now_utc=run_at + timedelta(minutes=5)
    )
    assert len(ok_res) == 2
    assert all(r["status"] == "COMPLETED" for r in ok_res)


@pytest.mark.asyncio
async def test_scheduler_manual_evaluation_interaction_no_duplicates(
    async_db: AsyncSession,
) -> None:
    """Manual evaluation followed by scheduler run never creates duplicate awards."""
    await achievement_engine.ensure_official_catalogue(async_db)
    await async_db.commit()

    ist = _get_tz("Asia/Kolkata")
    vp = await _seed_volunteer_with_points(
        async_db,
        points=Decimal("200.00"),
        created_at=datetime(2026, 7, 10, 9, 0, tzinfo=ist).astimezone(UTC),
    )

    # Manual admin evaluation runs first
    manual_granted = await achievement_engine.evaluate_period_leaderboard_badges(
        async_db, period_type="MONTH", period_key="2026-07"
    )
    assert manual_granted == 1
    await async_db.commit()

    scheduler = BadgePeriodScheduler()
    run_at = datetime(2026, 8, 1, 0, 5, tzinfo=ist).astimezone(UTC)
    sched_res = await scheduler.run_pending_evaluations(async_db, now_utc=run_at)
    month_res = [r for r in sched_res if r["period_key"] == "2026-07"]
    assert month_res[0]["awards_granted"] == 0

    total_awards = (
        await async_db.execute(
            select(func.count())
            .select_from(VolunteerAchievement)
            .where(
                VolunteerAchievement.volunteer_profile_id == vp.id,
                VolunteerAchievement.evaluation_period == "2026-07",
            )
        )
    ).scalar_one()
    assert total_awards == 1
