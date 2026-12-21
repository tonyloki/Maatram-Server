"""Automated Monthly (BDG-11) & Quarterly (BDG-10) Badge Evaluation Scheduler."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.models.admin import AuditLog
from src.services.achievement_engine import _get_tz, _period_date_range, achievement_engine

logger = get_logger(__name__)

# Stable 64-bit advisory lock key for distributed multi-worker badge scheduling
_SCHEDULER_ADVISORY_LOCK_KEY = 88421011


def get_previous_finalized_periods(now_utc: datetime | None = None) -> list[tuple[str, str]]:
    """Return the most recent finalized (MONTH, YYYY-MM) and (QUARTER, YYYY-Qn) in Asia/Kolkata."""
    now = now_utc or datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    ist = _get_tz("Asia/Kolkata")
    now_ist = now.astimezone(ist)

    # Previous calendar month in IST
    if now_ist.month == 1:
        prev_month_year, prev_month = now_ist.year - 1, 12
    else:
        prev_month_year, prev_month = now_ist.year, now_ist.month - 1
    month_key = f"{prev_month_year:04d}-{prev_month:02d}"

    # Previous calendar quarter in IST
    curr_q = (now_ist.month - 1) // 3 + 1
    if curr_q == 1:
        prev_q_year, prev_q = now_ist.year - 1, 4
    else:
        prev_q_year, prev_q = now_ist.year, curr_q - 1
    quarter_key = f"{prev_q_year:04d}-Q{prev_q}"

    candidates = [("MONTH", month_key), ("QUARTER", quarter_key)]
    finalized: list[tuple[str, str]] = []
    for p_type, p_key in candidates:
        _start_dt, end_dt = _period_date_range(p_type, p_key)
        if now >= end_dt:
            finalized.append((p_type, p_key))
    return finalized


class BadgePeriodScheduler:
    """Multi-worker safe scheduler for finalized monthly and quarterly badge evaluations."""

    async def _try_acquire_lock(self, db: AsyncSession) -> bool:
        """Acquire PostgreSQL transaction-scoped advisory lock; return True on SQLite."""
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            res = await db.execute(
                text("SELECT pg_try_advisory_xact_lock(:key)"),
                {"key": _SCHEDULER_ADVISORY_LOCK_KEY},
            )
            return bool(res.scalar_one())
        return True

    async def _is_period_completed(
        self, db: AsyncSession, period_type: str, period_key: str
    ) -> bool:
        """Check AuditLog to see if this finalized period was already completed."""
        rows = (
            await db.execute(
                select(AuditLog).where(AuditLog.action == "BADGE_PERIOD_SCHEDULER_RUN")
            )
        ).scalars().all()
        for row in rows:
            state = row.new_state or {}
            if (
                state.get("period_type") == period_type
                and state.get("period_key") == period_key
                and state.get("status") == "COMPLETED"
            ):
                return True
        return False

    async def run_pending_evaluations(
        self,
        db: AsyncSession,
        *,
        now_utc: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Evaluate any finalized previous month/quarter not yet completed."""
        now = now_utc or datetime.now(UTC)
        if not await self._try_acquire_lock(db):
            logger.debug("BadgePeriodScheduler skipped tick: advisory lock held by another worker.")
            return []

        results: list[dict[str, Any]] = []
        for period_type, period_key in get_previous_finalized_periods(now):
            if await self._is_period_completed(db, period_type, period_key):
                continue

            _start_dt, end_dt = _period_date_range(period_type, period_key)
            if now < end_dt:
                continue

            try:
                async with db.begin_nested():
                    granted = await achievement_engine.evaluate_period_leaderboard_badges(
                        db, period_type=period_type, period_key=period_key
                    )
                    db.add(
                        AuditLog(
                            actor_user_id=None,
                            action="BADGE_PERIOD_SCHEDULER_RUN",
                            resource_type="achievement_period",
                            resource_id=f"{period_type}:{period_key}",
                            old_state={},
                            new_state={
                                "period_type": period_type,
                                "period_key": period_key,
                                "awards_granted": granted,
                                "status": "COMPLETED",
                                "executed_at": now.isoformat(),
                            },
                            reason=f"Scheduled {period_type} badge evaluation for {period_key}",
                        )
                    )
                results.append(
                    {
                        "period_type": period_type,
                        "period_key": period_key,
                        "awards_granted": granted,
                        "status": "COMPLETED",
                    }
                )
                logger.info(
                    "Scheduled badge evaluation completed for %s %s (awards_granted=%d)",
                    period_type,
                    period_key,
                    granted,
                )
            except Exception as exc:
                logger.error(
                    "Scheduled badge evaluation failed for %s %s: %s",
                    period_type,
                    period_key,
                    exc,
                )
                try:
                    async with db.begin_nested():
                        db.add(
                            AuditLog(
                                actor_user_id=None,
                                action="BADGE_PERIOD_SCHEDULER_ERROR",
                                resource_type="achievement_period",
                                resource_id=f"{period_type}:{period_key}",
                                old_state={},
                                new_state={
                                    "period_type": period_type,
                                    "period_key": period_key,
                                    "status": "FAILED",
                                    "error": str(exc),
                                    "failed_at": now.isoformat(),
                                },
                                reason=f"Scheduled {period_type} evaluation error for {period_key}",
                            )
                        )
                except Exception:
                    pass
                results.append(
                    {
                        "period_type": period_type,
                        "period_key": period_key,
                        "status": "FAILED",
                        "error": str(exc),
                    }
                )

        await db.commit()
        return results


badge_scheduler = BadgePeriodScheduler()
