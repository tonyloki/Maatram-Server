# MAATRAM — P1.1 DATABASE PERFORMANCE OPTIMIZATION REPORT

**Branch:** `fix/priority-0-correctness-repair`

## 1. Repository & Query Optimizations

1. **`server/src/repositories/attendance_repo.py` (`list_by_event`)**:
   - Replaced nested `selectinload(AttendanceRecord.registration).selectinload(...).selectinload(...)` chains with `joinedload()` across `registration -> volunteer_profile -> user` and `registration -> event`, while keeping `selectinload(AttendanceRecord.corrections)` for the 1-to-many child collection.
   - **Measured Result** (`GET /api/v1/events/{id}/attendance`, 30 attendees): SQL queries reduced from **11 -> 7** (-36.4%).
2. **`server/src/services/achievement_engine.py` (`collect_volunteer_metrics`)**:
   - Consolidated 3 separate `point_transactions` queries (lifetime points/hours, distinct completed events, and rank-year points) into **1** conditional aggregate query (`CASE` + `COUNT(DISTINCT ...)`).
   - Replaced `.all()` + Python `len()` on leaderboard rank calculation with a SQL `COUNT(*)` subquery in both `achievement_engine.py` and `gamification_service.py` (`get_summary_by_profile_id`).

## 2. New PostgreSQL Indexes (`c3d4e5f6a7b8_p1_performance_indexes.py`)

Created Alembic migration `server/alembic/versions/c3d4e5f6a7b8_p1_performance_indexes.py` (`down_revision = "b2c3d4e5f6a7"`, **not applied to Supabase**; applied and verified on isolated local PostgreSQL 18 `maatram_p1_bench`):

1. `ix_notifications_user_unread_only` — Partial index on `notifications (user_id) WHERE is_read = false` (optimizes `GET /api/v1/notifications/unread-count` and unread inbox filtering).
2. `ix_points_volunteer_cycle_created` — Composite index on `point_transactions (volunteer_profile_id, cycle_year, created_at)` (optimizes year-filtered ledger pagination `GET /api/v1/gamification/ledger/me` and balance queries).
3. `ix_registrations_volunteer_created` — Composite index on `event_registrations (volunteer_profile_id, created_at)` (optimizes `GET /api/v1/registrations/me`).
4. `ix_audit_logs_resource_action_created` — Composite index on `audit_logs (resource_type, resource_id, action, created_at)` (optimizes event publication timestamp lookups in `collect_volunteer_metrics()`).

## 3. EXPLAIN ANALYZE Evidence (Isolated PostgreSQL 18)

Executed `ANALYZE; EXPLAIN ANALYZE` on `maatram_p1_bench`:
- Unread notifications count: `0.104 ms` execution time (1 heap page, `shared hit=13`).
- Volunteer year-filtered ledger (`LIMIT 20`): `Bitmap Index Scan` in `0.093 ms` (`shared hit=13`, quicksort `25kB`).
