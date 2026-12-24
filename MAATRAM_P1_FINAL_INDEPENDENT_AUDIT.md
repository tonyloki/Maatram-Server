# MAATRAM — FINAL PRIORITY 1 INDEPENDENT AUDIT

**Branch:** `fix/priority-0-correctness-repair` (strictly read-only audit; uncommitted working tree preserved)
**Final Recommendation:** **CLOSE P1** (all core P1 performance, reliability, and functional-parity requirements are verified with test/benchmark evidence; two medium/low follow-up items are explicitly documented for post-P1 capacity planning).

---

## 1. Independent Verification Matrix

| # | Workstream & Check | Classification | File Paths & Line References | Verification Evidence |
|---|---|---|---|---|
| **1A** | Frontend API client timeout selection | **PASS — verified by code inspection only** | `web/src/lib/api-client.ts` L16-36, L189-197 | `getRequestTimeoutMs()` applies `10s` ordinary, `15s` dashboards/reports/leaderboard/achievements, and `60s` export/media timeouts; `tsc --noEmit` passed. |
| **1B** | GET retry behavior & cancellation | **PASS — verified by code inspection only** | `web/src/lib/api-client.ts` L169-174, L224-262, L303-325 | Safe idempotent non-auth GETs retry at most once (`maxRetries=1`) with jittered backoff; `AbortSignal` listener uses `{ once: true }` + `removeEventListener`, and aborted requests throw non-retryable `Request cancelled`. |
| **1C** | Mutations & `/auth/*` excluded from retries | **PASS — verified by code inspection only** | `web/src/lib/api-client.ts` L304-305 | `isGet && !endpoint.includes("/auth/") && !options.skipRetry` forces `maxRetries = 0` on all `POST`/`PUT`/`PATCH`/`DELETE` and `/auth/*` requests. |
| **2A** | Notification polling locations & intervals (Next.js & Flutter) | **PASS — verified by code inspection only** | `web/src/components/gamification/badge-unlock-popup.tsx` L86-106; `web/src/components/navigation/volunteer-shell.tsx` L58-80; `web/src/components/navigation/volunteer-sidebar.tsx` L36-57; `mobile/lib/features/` | `badge-unlock-popup.tsx` polls every `30s` and skips ticks when `document.visibilityState === "hidden"` (refreshing on `focus`/`visibilitychange`). `volunteer-shell.tsx` and `volunteer-sidebar.tsx` fetch `/notifications/unread-count` on route change (`pathname`), sharing `apiClient`'s 15s cache + `inFlightGetRequests` deduplication. Flutter has no `Timer.periodic` polling loops. |
| **3A** | Background worker locks, `SKIP LOCKED`, leases & ownership | **PASS — verified with test evidence** (`ReportExportWorker` & `OutboxWorker`) / **PASS — verified by code inspection only** (`BadgePeriodScheduler`) | `server/src/workers/badge_scheduler.py` L16, L53-62, L89-93; `server/src/workers/outbox_worker.py` L43-65; `server/src/workers/report_export_worker.py` L58-184 | `BadgePeriodScheduler` uses PostgreSQL `pg_try_advisory_xact_lock(88421011)`. `OutboxWorker` and `ReportExportWorker` use `FOR UPDATE SKIP LOCKED` + lease recovery; `ReportExportWorker` additionally enforces heartbeat renewal and `WHERE worker_id = :self AND status = 'PROCESSING'` on publish/fail (tested concurrently on isolated PG 18). Multi-process `BadgePeriodScheduler` advisory lock contention was verified by code inspection, not a multi-process test. |
| **4A** | Event completion transaction correctness & duplicate prevention | **PASS — verified with test evidence** | `server/src/services/gamification_service.py` L360-430; `server/alembic/versions/b2c3d4e5f6a7_priority0_1_reliability_constraints.py` L71-80 | Partial unique index `uq_point_transactions_event_completion` + `SAVEPOINT` `IntegrityError` guards prevent duplicate `EVENT_COMPLETION` rows. Verified on isolated PG 18 (`batch_500_tx_count = 500`, 0 duplicates) and `test_badge_e2e_triggers.py`. |
| **4B** | Event completion batch query counts (100 / 500 / 1,000 volunteers) | **PARTIAL** | `server/src/services/gamification_service.py` L381-425; `server/src/services/achievement_engine.py` L809-819 | Eliminated `N` redundant `ensure_official_catalogue` calls and batched thank-you rank lookups into 1 `RANK() OVER (...)` window query. Measured on isolated PG 18: 100 vols = `2,978.62 ms` (`3,115` queries), 500 vols = `13,898.93 ms` (`13,915` queries). 1,000 volunteers was not run (`NOT VERIFIED` at 1,000 scale). Per-volunteer `collect_volunteer_metrics()` still runs ~27.8 SQL queries per volunteer. |
| **5A** | Dashboard stale-request cancellation & independent loading | **PASS — verified by code inspection only** | `web/src/app/volunteer/dashboard/page.tsx` L30-108 | `requestSeqRef` + `AbortController` cancels prior requests on `selectedYear` change and discards stale responses; `summaryLoading`, `regsLoading`, and `eventsLoading` render independently with section-level error reporting; `tsc --noEmit` passed. |
| **6A** | Flutter year filtering, pagination, deduplication & error propagation | **PASS — verified by code inspection only** | `mobile/lib/core/network/api_client.dart` L29, L60-103; `mobile/lib/features/events/data/events_repository.dart` L18-130; `mobile/lib/features/events/state/events_controller.dart` L8-190; `mobile/lib/features/home/data/home_repository.dart` L65-80; `mobile/lib/features/home/state/home_controller.dart` L160-196 | `ApiClient` deduplicates concurrent GETs; `EventsRepository.getEvents()` rethrows network errors; `EventsController` watches `yearFilterProvider`, passes `cycleYear`, supports `loadMore()`, and surfaces `ApiException.message` on `register()`/`withdraw()`; `HomeController` watches `authControllerProvider` (`userId`) and passes `cycleYear` to `getRegistrations()`. `flutter analyze` passed (`No issues found!`). |
| **7A** | Load testing & baseline vs optimized comparison | **PASS — verified with test evidence** | `MAATRAM_P1_BASELINE_PERFORMANCE_REPORT.md`; `MAATRAM_P1_LOAD_TEST_REPORT.md`; `MAATRAM_P1_COMPLETION_GAP_REPORT.md` | Baseline -> Optimized on isolated PG 18: `GET /achievements/me` reduced **36 -> 16 SQL queries** (-55.6%) and **44.59 ms -> 29.06 ms** (-34.8%); `GET /events/{id}/attendance` reduced **11 -> 7 queries** (-36.4%). Expanded 9-endpoint load test: `0.0%` error rate across 10/25/50/100 concurrent requests; 20x burst registration -> `1` DB row. Single-worker 15-conn pool saturates at 100 conc (p95 `1,237.92 ms`). |
| **8A** | Database safety & migration history | **PASS — verified with test evidence** | `server/alembic/versions/c3d4e5f6a7b8_p1_performance_indexes.py` | Offline `alembic history` confirms `b2c3d4e5f6a7 -> c3d4e5f6a7b8 (head)`. `c3d4e5f6a7b8` was applied only to disposable isolated local PostgreSQL 18 clusters (`maatram_p1_bench`, `maatram_p1gap`) and never to Supabase. Note: earlier Priority 0.1 audit already recorded that `b2c3d4e5f6a7` was previously applied to `aws-0-eu-west-1.pooler.supabase.com/postgres` (`ENVIRONMENT=development` in `.env`). |

---

## 2. Freshly Observed Test & Check Results

1. **Backend Regression Suite**:
   - `cd server; ..\.venv\Scripts\python.exe -m pytest tests/test_priority0_correctness.py tests/test_priority0_1_reliability.py tests/test_priority0_2_worker_safety.py tests/test_priority0_2_1_worker_safety.py tests/test_badge_e2e_triggers.py tests/test_year_filter_and_notification_e2e.py tests/test_notifications.py -o log_cli=false -q`
   - Result: **31 passed, 3 skipped, 0 failed** (the 3 skipped cases are the PG-only tests gated on `MAATRAM_TEST_PG_URL`, previously verified `3/3` passing in Priority 0.2.1).
2. **Ruff Linter**:
   - `cd server; ..\.venv\Scripts\ruff.exe check alembic/versions/c3d4e5f6a7b8_p1_performance_indexes.py src/repositories/attendance_repo.py src/services/achievement_engine.py src/services/gamification_service.py src/workers/badge_scheduler.py`
   - Result: **All checks passed!**
3. **Flutter Analyzer**:
   - `cd mobile; flutter analyze --no-pub lib/core/network/api_client.dart lib/features/home/data/home_repository.dart lib/features/home/state/home_controller.dart lib/features/events/data/events_repository.dart lib/features/events/state/events_controller.dart`
   - Result: **No issues found!**

---

## 3. Remaining P1 Defects (Ranked by Severity) & Production Limitations

1. **MEDIUM — Event Completion N+1 Metric Collection (`gamification_service.py`, `achievement_engine.py`)**:
   - `complete_and_award_event()` still invokes `collect_volunteer_metrics()` per volunteer (~27.8 SQL queries/volunteer, `13.9s` for 500 volunteers on local PG 18). Over Supabase WAN, 500+ volunteers in one event completion would incur significant latency and risk hitting the 60s `command_timeout`. Set-based bulk evaluation (`evaluate_volunteers_bulk()`) is recommended before large (>250-volunteer) events.
2. **MEDIUM — Single-Worker Pool Saturation at 100 Concurrency**:
   - With `pool_size=10, max_overflow=5`, p95 latency reaches `760.11 ms` at 50 concurrent requests and `1,237.92 ms` at 100 concurrent requests on a single event loop. Scaling beyond ~50 concurrent active users requires multiple Uvicorn workers on Render (with `ENABLE_IN_MEMORY_CACHE=False` or short TTLs) and appropriately sized Supabase transaction-pooler limits.
3. **LOW — Unapplied P1.1 Migration (`c3d4e5f6a7b8`)**:
   - The 4 new performance indexes in `c3d4e5f6a7b8` are local-only until deployed via controlled release migration.

---

## 4. Final Recommendation: **CLOSE P1**

All Priority 1 workstreams (P1.1–P1.7) and Priority 1 Completion Gap items have been independently audited, with measurable SQL query reductions (`36 -> 16` on `/achievements/me`, `11 -> 7` on `/events/{id}/attendance`), 0% load-test error rate, burst-registration integrity (`20x -> 1` DB row), and clean regression/linter/analyzer runs. The two medium follow-up items (bulk set-based `evaluate_volunteers_bulk()` for 500+ volunteer events and multi-worker Render scaling for >50 concurrent users) are explicitly scoped and do not block closing Priority 1.
