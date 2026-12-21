# Automated Monthly & Quarterly Badge Evaluation Scheduler

## 1. Overview
`BadgePeriodScheduler` (`server/src/workers/badge_scheduler.py`) automates period-based leaderboard badges:
- **Monthly (`BDG-11` Impact Champion)**: Evaluates the previous calendar month (`YYYY-MM`) after month-end in `Asia/Kolkata`.
- **Quarterly (`BDG-10` Top 10 Trailblazer)**: Evaluates the previous calendar quarter (`YYYY-Qn`) after quarter-end in `Asia/Kolkata`.

## 2. Timezone & Finalization Boundaries
- `get_previous_finalized_periods(now_utc)` converts `now_utc` to `Asia/Kolkata` (`UTC+5:30`), computes the immediately preceding month and quarter, and verifies `now_utc >= end_dt` via `_period_date_range()`.
- Unfinished periods are never evaluated.

## 3. Multi-Worker Safety & Idempotency
1. **Distributed Coordination**: On PostgreSQL, `_try_acquire_lock()` acquires transaction-scoped `pg_try_advisory_xact_lock(88421011)` so concurrent FastAPI workers do not execute duplicate evaluations.
2. **Completion Tracking**: Checks `audit_logs` for `action = 'BADGE_PERIOD_SCHEDULER_RUN'` with matching `period_type`, `period_key`, and `status = 'COMPLETED'`.
3. **Database Constraint**: `achievement_engine.evaluate_period_leaderboard_badges()` enforces `uq_volunteer_achievement_period` (`volunteer_profile_id`, `achievement_id`, `evaluation_period`), ensuring manual and scheduled runs never create duplicate awards.

## 4. Failure Recovery & Lifespan Integration
- Runs non-blockingly in `server/src/main.py` (`_run_badge_scheduler_loop`, 300s interval) with graceful `asyncio.CancelledError` shutdown.
- Failures inside a nested savepoint record `AuditLog(action='BADGE_PERIOD_SCHEDULER_ERROR', status='FAILED')` and leave the period eligible for automatic retry on the next tick.
