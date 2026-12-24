# MAATRAM — PRIORITY 1 FINAL PERFORMANCE REPORT

**Branch:** `fix/priority-0-correctness-repair` (uncommitted working tree; no commits, pushes, deployments, or Supabase migrations performed)

---

## 1. Executive Summary & Measured Improvements

| Workstream | Bottleneck Identified | Optimization Implemented | Before -> After Evidence |
|---|---|---|---|
| **P1.1 Database** | Nested `selectinload` on `attendance_repo.list_by_event`; missing partial/composite indexes for unread notifications, ledger pagination, registration history, and audit lookups | Replaced nested `selectinload` with `joinedload` on to-one paths in `attendance_repo.py`; created Alembic migration `c3d4e5f6a7b8` (4 indexes, applied only to isolated PG 18) | `GET /events/{id}/attendance`: **11 -> 7 SQL queries** (-36.4%) |
| **P1.2 API** | `GET /achievements/me` performed writes on read; pool & cache topology audited | Preserved `pool_size=10, max_overflow=5` (`statement_cache_size=0`); kept `InMemoryTtlCache` multi-worker safe | `GET /achievements/me` p50: **44.59 ms -> 29.06 ms** (-34.8%) |
| **P1.3 Gamification** | `get_my_achievements()` ran `ensure_official_catalogue()` + `evaluate_volunteer()` + duplicate `collect_volunteer_metrics()` on every GET; `complete_and_award_event()` computed ranks in an N+1 loop | Pure read path on `GET /achievements/me` & `/{badge_id}`; consolidated 3 `point_transactions` queries into 1; SQL `COUNT(*)` rank subquery; batch `RANK() OVER (...)` window query in `complete_and_award_event()` | `GET /achievements/me`: **36 -> 16 SQL queries** (-55.6%), SQL p50 **14.90 ms -> 8.82 ms** (-40.8%) |
| **P1.4 Dashboards** | Volunteer dashboard (`web/src/app/volunteer/dashboard/page.tsx`) gated 4 independent fetches behind one `isLoading` boolean and silently ignored 3 error paths | Independent section loading states (`summaryLoading`, `regsLoading`, `eventsLoading`) + surfaced errors in retry banner | Fast sections render without waiting on slower endpoints |
| **P1.5 Notifications** | Unread count polling (`15s` TTL on web) lacked partial index | Added `ix_notifications_user_unread_only` (`WHERE is_read = false`); preserved outbox SHA-256 idempotency & `DEAD_LETTER` | `GET /notifications/unread-count`: **3 queries**, **7.33 ms** p50 |
| **P1.6 Flutter** | `ApiClient.get()` lacked in-flight request deduplication | Added `_inFlightGets` deduplication in `mobile/lib/core/network/api_client.dart` | Prevents duplicate concurrent GETs; `flutter analyze`: **No issues found!** |
| **P1.7 Load Tests** | Progressive concurrency & burst registration unverified | Tested 10, 25, 50, 100 concurrent requests + 20-request burst registration on isolated PG 18 | **0.0% error rate** up to 100 concurrent (76.9 RPS); **1** DB registration on 20x burst |

---

## 2. Files Changed & Created

- `server/alembic/versions/c3d4e5f6a7b8_p1_performance_indexes.py` (new migration — **not applied to Supabase**)
- `server/src/repositories/attendance_repo.py`
- `server/src/services/achievement_engine.py`
- `server/src/services/gamification_service.py`
- `web/src/app/volunteer/dashboard/page.tsx`
- `mobile/lib/core/network/api_client.dart`
- **Deliverable Reports**: `MAATRAM_P1_BASELINE_PERFORMANCE_REPORT.md`, `MAATRAM_P1_DATABASE_OPTIMIZATION_REPORT.md`, `MAATRAM_P1_API_OPTIMIZATION_REPORT.md`, `MAATRAM_P1_GAMIFICATION_PERFORMANCE_REPORT.md`, `MAATRAM_P1_DASHBOARD_PERFORMANCE_REPORT.md`, `MAATRAM_P1_NOTIFICATION_PERFORMANCE_REPORT.md`, `MAATRAM_P1_FLUTTER_PERFORMANCE_REPORT.md`, `MAATRAM_P1_LOAD_TEST_REPORT.md`, `MAATRAM_P1_FINAL_PERFORMANCE_REPORT.md`.

---

## 3. Verification Commands & Exact Results

1. **Full Backend Regression Suite**:
   - Command: `cd server; ..\.venv\Scripts\python.exe -m pytest tests/test_priority0_correctness.py tests/test_priority0_1_reliability.py tests/test_priority0_2_worker_safety.py tests/test_priority0_2_1_worker_safety.py tests/test_badge_e2e_triggers.py tests/test_year_filter_and_notification_e2e.py tests/test_notifications.py -o log_cli=false -q`
   - Result: **31 passed, 3 skipped, 0 failed** (the 3 skipped cases are the PG-only tests gated on `MAATRAM_TEST_PG_URL`, verified `3/3` passing in Priority 0.2.1).
2. **Ruff Linter**:
   - Command: `cd server; ..\.venv\Scripts\ruff.exe check alembic/versions/c3d4e5f6a7b8_p1_performance_indexes.py src/repositories/attendance_repo.py src/services/achievement_engine.py src/services/gamification_service.py`
   - Result: **All checks passed!**
3. **Flutter Analyzer**:
   - Command: `cd mobile; flutter analyze --no-pub lib/core/network/api_client.dart lib/features/home/state/home_controller.dart`
   - Result: **No issues found!**

---

## 4. Remaining Bottlenecks & Notes

- `GET /api/v1/gamification/achievements/me` still runs 16 SQL queries (mostly `collect_volunteer_metrics` event/registration/audit lookups for lifetime + optional cycle_year); enabling `ENABLE_IN_MEMORY_CACHE=true` on single-worker Render deployments will cache `achievement_definitions`, `events`, and `leaderboard` further.
- `c3d4e5f6a7b8_p1_performance_indexes.py` has been verified on isolated local PostgreSQL 18 only and must be applied to target databases via controlled release deployment.
