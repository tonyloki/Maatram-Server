# MAATRAM — PRIORITY 1 COMPLETION GAP REPORT

**Branch:** `fix/priority-0-correctness-repair` (uncommitted working tree; no commits, pushes, deployments, or Supabase operations performed)

---

## 1. Gap Closure Matrix

| # | Area | Status | Original Finding | Existing / Updated Implementation | Remaining Defect / Limitation |
|---|---|---|---|---|---|
| **1** | **Frontend Retry & Timeout (`web/src/lib/api-client.ts`)** | **COMPLETE** | Flat `30s` timeout + `maxRetries=2` (3 attempts + 1s/2s backoff = `93+` seconds worst case). | Added `getRequestTimeoutMs()` (`10s` ordinary, `15s` dashboards/reports/leaderboard/achievements, `60s` export/media), reduced default GET retries to `maxRetries=1` (0 for `/auth/*` & mutations), added `{ once: true }` + `removeEventListener` on `AbortSignal`, and mapped user aborts to non-retryable `Request cancelled`. | None for web `apiClient`. |
| **2** | **Notification Optimization (`badge-unlock-popup.tsx`, `api-client.ts`)** | **COMPLETE** | `badge-unlock-popup.tsx` polled `/notifications/me?unread_only=true` every `15s` even in background tabs. | Increased popup polling to `30s`, skipped ticks when `document.visibilityState === "hidden"`, added `visibilitychange` immediate refresh, and preserved `15s` `/unread-count` cache + partial index `ix_notifications_user_unread_only`. | Uses polling rather than WebSockets (justified to avoid extra infra). |
| **3** | **Background Worker Scalability (`badge_scheduler.py`, `outbox_worker.py`, `report_export_worker.py`)** | **COMPLETE** | Potential duplicate work across multiple FastAPI instances. | Verified `BadgePeriodScheduler.run_pending_evaluations()` already uses PostgreSQL `pg_try_advisory_xact_lock(88421011)`; `OutboxWorker` and `ReportExportWorker` use `FOR UPDATE SKIP LOCKED` + lease recovery. | None in worker coordination. |
| **4** | **Event Completion Batch Optimization (`gamification_service.py`, `achievement_engine.py`)** | **PARTIAL** | `complete_and_award_event()` evaluated achievements and ranks per volunteer inside an N-volunteer loop. | Eliminated `N` redundant `ensure_official_catalogue(db)` calls by passing `definitions=badge_defs` into `evaluate_volunteer()` and batched thank-you email rank lookups into 1 `RANK() OVER (...)` query. Measured on PG 18: 100 vols = `2,978.62 ms` (`3,115` SQL queries), 500 vols = `13,898.93 ms` (`13,915` SQL queries, `500` exact `EVENT_COMPLETION` rows). | `evaluate_volunteer()` still queries `collect_volunteer_metrics()` per volunteer (~27.8 SQL queries/volunteer). A fully set-based `evaluate_volunteers_bulk()` for 1,000+ volunteers in <2s remains a future optimization. |
| **5** | **Dashboard Correctness Under Concurrency (`web/src/app/volunteer/dashboard/page.tsx`)** | **COMPLETE** | Year-filter switch could let slower previous-year responses overwrite newer-year state. | Added `requestSeqRef` + `AbortController` cancellation per `loadDashboardData()` call, cancelling previous in-flight fetches on `selectedYear` change and discarding stale responses. | None. |
| **6** | **Flutter Performance & Functional Parity (`events_repository.dart`, `events_controller.dart`, `home_repository.dart`, `home_controller.dart`)** | **COMPLETE** | `EventsRepository.getEvents()` returned `[]` on network error; `registerForEvent` / `withdrawRegistration` swallowed `ApiException`; `cycleYear` was missing from `EventsController` & `HomeRepository.getRegistrations()`; `EventsController` lacked pagination. | `getEvents()` now rethrows errors to `EventsController` (preserving `ApiException.message` in `errorMessage`); `register()`/`withdraw()` preserve `ApiException.message`; `eventsControllerProvider` watches `yearFilterProvider` and propagates `cycleYear` + `HomeController` passes `cycleYear` to `getRegistrations()`; added `page`, `hasMore`, `loadMore()` pagination. | Other secondary Flutter tabs not modified were audited only where listed. |
| **7** | **Expanded Load Testing (`scratch/p1_expanded_load_test.py`)** | **COMPLETE** (with honest target disclosure) | Needed expanded workload across auth/profile, dashboards, events, attendance, reports, notifications, leaderboard, achievements, and batch completion. | Executed 10 / 25 / 50 / 100 concurrent workload on isolated PG 18 (`0.0%` error rate across all stages; 20x burst registration -> 1 DB row). | Single-worker `pool_size=10, max_overflow=5` queues at 50–100 concurrent requests (p95 `760.11 ms` at 50 conc, `1237.92 ms` at 100 conc); sub-500 ms p95 at 100 concurrent requires multi-worker/larger pool tuning. |

---

## 2. Files Changed

- `web/src/lib/api-client.ts`
- `web/src/components/gamification/badge-unlock-popup.tsx`
- `web/src/app/volunteer/dashboard/page.tsx`
- `server/src/services/achievement_engine.py`
- `server/src/services/gamification_service.py`
- `mobile/lib/features/home/data/home_repository.dart`
- `mobile/lib/features/home/state/home_controller.dart`
- `mobile/lib/features/events/data/events_repository.dart`
- `mobile/lib/features/events/state/events_controller.dart`

---

## 3. Exact Test Evidence

1. **Isolated PostgreSQL 18 Expanded Load Test & Batch Completion (`127.0.0.1:5433/maatram_p1gap`)**:
   - `complete_100`: `200 OK`, `2,978.62 ms`, `3,115` SQL queries.
   - `complete_500`: `200 OK`, `13,898.93 ms`, `13,915` SQL queries, `batch_500_tx_count = 500`.
   - `10` concurrent: `22.6 RPS`, p50 `327.62 ms`, p95 `437.29 ms`, p99 `437.29 ms`, `0.0%` errors, `56` SQL queries.
   - `25` concurrent: `48.8 RPS`, p50 `390.34 ms`, p95 `456.12 ms`, p99 `485.68 ms`, `0.0%` errors, `150` SQL queries.
   - `50` concurrent: `58.4 RPS`, p50 `617.39 ms`, p95 `760.11 ms`, p99 `795.90 ms`, `0.0%` errors, `292` SQL queries.
   - `100` concurrent: `74.1 RPS`, p50 `915.37 ms`, p95 `1,237.92 ms`, p99 `1,277.41 ms`, `0.0%` errors, `596` SQL queries.
   - `burst_reg_20x_db_count`: `1`.
2. **Backend Regression Suite**:
   - `cd server; ..\.venv\Scripts\python.exe -m pytest tests/test_priority0_correctness.py tests/test_priority0_1_reliability.py tests/test_priority0_2_worker_safety.py tests/test_priority0_2_1_worker_safety.py tests/test_badge_e2e_triggers.py tests/test_year_filter_and_notification_e2e.py tests/test_notifications.py -o log_cli=false -q`: **31 passed, 3 skipped, 0 failed**.
3. **Ruff**: `All checks passed!`
4. **TypeScript (`web/`)**: `npx tsc --noEmit` exited `0` (0 errors).
5. **Flutter Analyzer (`mobile/`)**: `flutter analyze --no-pub ...` -> `No issues found!`.
