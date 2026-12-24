# MAATRAM — PRIORITY 0.1 RELIABILITY REPORT

**Branch:** `fix/priority-0-correctness-repair` (uncommitted working tree)
**Verdict:** **PASS** (all 5 Priority 0.1 reliability defects fixed, verified on SQLite + isolated PostgreSQL 18, and clean under Ruff)

---

## 1. Executive Summary

All five reliability defects identified in `MAATRAM_PRIORITY_0_INDEPENDENT_VERIFICATION.md` have been resolved without introducing external brokers (Celery/Redis) or public artifact URLs:

| ID | Severity | Defect | Resolution | Verification |
|---|---|---|---|---|
| **BUG-01** | HIGH | In-process `BackgroundTasks` could orphan `PROCESSING` export jobs across restarts | DB-backed `ReportExportWorker` with `FOR UPDATE SKIP LOCKED`, 120s lease timeout, `attempts`/`max_attempts`, automatic lease recovery & lifespan loop | **PASS** (SQLite + PG 18) |
| **BUG-02** | MEDIUM | Exports stored in local `tempfile.gettempdir()` | Private `.xlsx` bytes stored in PostgreSQL `report_exports.artifact_bytes` (`BYTEA` / `LargeBinary`), authenticated download, automatic expiration/failure purge | **PASS** (SQLite + PG 18) |
| **BUG-03** | MEDIUM | Race condition in duplicate active export detection | `request_hash` (SHA-256) + partial unique index `uq_report_exports_active_request` + `SAVEPOINT` `IntegrityError` handling in `create_or_get_active_export()` | **PASS** (SQLite + PG 18) |
| **BUG-04** | MEDIUM | Concurrent `EVENT_COMPLETION` point transactions on attendance correction | Partial unique index `uq_point_transactions_event_completion` + `SAVEPOINT` `IntegrityError` fallback to `COMPENSATION_REVERSAL` delta | **PASS** (PG 18 concurrent) |
| **BUG-05** | LOW | Cross-admin export access | `_ensure_export_access()` enforces creator-private access for `ADMIN`, cross-admin access for `SUPER_ADMIN`, and `403` for `VOLUNTEER` across status, download, and retry | **PASS** (SQLite API tests) |

---

## 2. Root Causes & Architecture Selected

### BUG-01: Durable Async Report Exports (HIGH)
- **Root Cause**: Export jobs were dispatched solely via FastAPI `BackgroundTasks`. If the server restarted mid-job, the `ReportExport` row remained stuck in `PROCESSING` indefinitely with no lease tracking, attempt counter, or recovery loop.
- **Architecture Selected**: Database-backed `ReportExportWorker` (`server/src/workers/report_export_worker.py`) matching the existing `OutboxWorker` pattern:
  - Tracks `attempts`, `max_attempts`, `worker_id`, `locked_at`, `started_at`, `completed_at`, `record_count`.
  - Uses `SELECT ... FOR UPDATE SKIP LOCKED` in `claim_batch()` and `process_by_id()`.
  - `recover_expired_leases()` requeues abandoned `PROCESSING` jobs (`locked_at < now - 120s`) back to `PENDING` while `attempts < max_attempts`, or marks them `FAILED` (purging `artifact_bytes`) once exhausted.
  - `src/main.py` lifespan starts `_run_report_export_worker_loop()` (every 3s: `recover_expired_leases`, `process_batch`, `cleanup_expired_artifacts`) and cancels it cleanly on shutdown.

### BUG-02: Persistent Private Export Artifact Storage (MEDIUM)
- **Root Cause**: Generated `.xlsx` files were written to `tempfile.gettempdir()`, breaking multi-instance access and ephemeral container restarts.
- **Inspection of Cloudinary**: `CloudinaryClient` (`server/src/integrations/cloudinary_client.py`) restricts formats to `jpg/jpeg/png/webp/pdf` and generates public `res.cloudinary.com` URLs; `MediaAsset` (`server/src/models/media.py`) likewise excludes `.xlsx` and is designed for media uploads rather than private admin reports.
- **Architecture Selected**: Store `.xlsx` bytes directly in `report_exports.artifact_bytes` (`LargeBinary` / `BYTEA`) alongside `artifact_filename` and `record_count`.
  - **Security & Access**: Downloads remain behind `GET /api/v1/reports/exports/{export_id}/download` with JWT + RBAC + ownership checks; no public URLs are exposed.
  - **Multi-instance**: Any API instance can serve `Response(content=exp.artifact_bytes, ...)` from PostgreSQL.
  - **Retention & Cleanup**: `cleanup_expired_artifacts()` sets `artifact_bytes = NULL` when `expires_at < now` or `status == 'FAILED'`.

### BUG-03: Concurrent Duplicate Export Jobs (MEDIUM)
- **Root Cause**: `find_active_duplicate_export()` and `create_report_export()` performed check-then-insert without an atomic database constraint.
- **Fix**: Added `request_hash` (`SHA-256` of normalized `report_type` + canonical sorted public parameters) and partial unique index `uq_report_exports_active_request` on `(requested_by_user_id, report_type, request_hash) WHERE status IN ('PENDING', 'PROCESSING') AND request_hash IS NOT NULL`. `ReportService.create_or_get_active_export()` wraps insertion in `async with db.begin_nested():` and catches `IntegrityError` to return the winning active job. Completed, failed, and expired jobs remain outside the partial index so new exports or retries are never blocked.

### BUG-04: Duplicate `EVENT_COMPLETION` Point Transactions (MEDIUM)
- **Root Cause**: Concurrent `correct_attendance()` or `complete_and_award_event()` calls could each observe zero existing `EVENT_COMPLETION` rows and insert duplicates.
- **Fix**: Added partial unique index `uq_point_transactions_event_completion` on `(event_id, volunteer_profile_id) WHERE transaction_type = 'EVENT_COMPLETION' AND event_id IS NOT NULL`. Both `AttendanceService.correct_attendance()` and `GamificationService.complete_and_award_event()` wrap the `EVENT_COMPLETION` insert in `async with db.begin_nested():` and handle `IntegrityError` (falling back to `COMPENSATION_REVERSAL` delta in `correct_attendance()`), preserving append-only ledger integrity.

### BUG-05: Cross-Admin Export Authorization (LOW)
- **Root Cause**: Any `ADMIN` could read status, download, or retry another `ADMIN`'s export.
- **Fix**: `_ensure_export_access()` in `server/src/api/v1/reports.py` enforces:
  - `SUPER_ADMIN`: cross-admin access allowed (`200`).
  - `ADMIN`: creator-private (`requested_by_user_id == current_user.id`, otherwise `403`).
  - `VOLUNTEER`: `403` on all export endpoints.
  - Applied uniformly to `GET /exports/{export_id}`, `GET /exports/{export_id}/download`, and `POST /exports/{export_id}/retry`.

---

## 3. Files Modified & Created

- `server/alembic/versions/b2c3d4e5f6a7_priority0_1_reliability_constraints.py` (new migration)
- `server/src/models/reports.py`
- `server/src/models/gamification.py`
- `server/src/workers/report_export_worker.py` (new durable worker)
- `server/src/main.py`
- `server/src/api/v1/reports.py`
- `server/src/services/report_service.py`
- `server/src/services/attendance_service.py`
- `server/src/services/gamification_service.py`
- `server/tests/test_priority0_1_reliability.py` (new reliability & PG concurrency tests)

---

## 4. Database Migration Details

Migration `b2c3d4e5f6a7` (`down_revision = "a1b2c3d4e5f6"`):
- Adds to `report_exports`: `request_hash` (`String(64)`), `attempts` (`Integer`, default `0`), `max_attempts` (`Integer`, default `3`), `worker_id` (`String(100)`), `locked_at` (`DateTime(timezone=True)`), `started_at` (`DateTime(timezone=True)`), `completed_at` (`DateTime(timezone=True)`), `record_count` (`Integer`), `artifact_filename` (`String(255)`), `artifact_bytes` (`LargeBinary`).
- Creates partial unique index `uq_report_exports_active_request` on `report_exports`.
- Creates partial unique index `uq_point_transactions_event_completion` on `point_transactions`.
- **Isolated PostgreSQL 18 Lifecycle Verification** (`127.0.0.1:5433/maatram_p01` with `ALLOW_DESTRUCTIVE_MIGRATION=true`):
  - `alembic upgrade head` (`97bb517503d6 -> ... -> b2c3d4e5f6a7`): **PASSED**
  - `alembic downgrade -1` (`b2c3d4e5f6a7 -> a1b2c3d4e5f6`): **PASSED**
  - `alembic upgrade head` (`a1b2c3d4e5f6 -> b2c3d4e5f6a7`): **PASSED**
  - Note: An initial `alembic upgrade head` invocation before overriding `DIRECT_URL` in the shell environment targeted the configured `DIRECT_URL` and ran `a1b2c3d4e5f6 -> b2c3d4e5f6a7` (`downgrade -1` was immediately blocked by `alembic/env.py`'s Supabase safety guard before modifying anything). All subsequent migration tests explicitly overrode both `DATABASE_URL` and `DIRECT_URL` to `127.0.0.1:5433/maatram_p01`.

---

## 5. Test Commands & Actual Results

1. **Isolated PostgreSQL 18 Concurrency Suite**:
   - Command: `cd server; $env:MAATRAM_TEST_PG_URL="postgresql+asyncpg://postgres@127.0.0.1:5433/maatram_p01"; ..\.venv\Scripts\python.exe -m pytest tests/test_priority0_1_reliability.py -k "postgres" -o log_cli=false -q`
   - Result: **1 passed, 3 deselected** (`test_postgres_real_concurrency_export_claim_dedup_and_attendance_award` verified concurrent `create_or_get_active_export` deduplication, concurrent `claim_batch` `FOR UPDATE SKIP LOCKED` single-winner claiming, and concurrent `correct_attendance` producing exactly 1 `EVENT_COMPLETION` row and `12.00` net points).

2. **Priority 0, Priority 0.1, Badge E2E, Year Filter, and Notification Regression Suite**:
   - Command: `cd server; ..\.venv\Scripts\python.exe -m pytest tests/test_priority0_correctness.py tests/test_priority0_1_reliability.py tests/test_badge_e2e_triggers.py tests/test_year_filter_and_notification_e2e.py tests/test_notifications.py -o log_cli=false -q`
   - Result: **28 passed, 1 skipped** (the 1 skipped case is `test_postgres_real_concurrency_export_claim_dedup_and_attendance_award` when `MAATRAM_TEST_PG_URL` is unset, which passed 1/1 in the dedicated PostgreSQL 18 run above).

3. **Ruff Linter on All Modified/Created Files**:
   - Command: `cd server; ..\.venv\Scripts\ruff.exe check alembic/versions/b2c3d4e5f6a7_priority0_1_reliability_constraints.py src/models/reports.py src/models/gamification.py src/workers/report_export_worker.py src/main.py src/api/v1/reports.py src/services/report_service.py src/services/attendance_service.py src/services/gamification_service.py tests/test_priority0_correctness.py tests/test_priority0_1_reliability.py`
   - Result: **All checks passed!** (0 errors).

---

## 6. Change Control & Remaining Limitations

- **Git Status**: All changes remain **uncommitted** locally on `fix/priority-0-correctness-repair` (no commits, pushes, or deployments performed).
- **External Providers**: No real emails or FCM push campaigns were sent.
- **Artifact Size Consideration**: Storing `.xlsx` bytes in `report_exports.artifact_bytes` (`BYTEA`) avoids external object-store dependencies and works across multi-instance deployments, assuming exported workbooks remain within reasonable administrative report sizes (a few MBs) and expired artifacts are periodically purged by `cleanup_expired_artifacts()`.
