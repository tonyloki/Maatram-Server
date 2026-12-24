# MAATRAM — PRIORITY 0.2.1 FINAL WORKER SAFETY REPAIR REPORT

**Branch:** `fix/priority-0-correctness-repair` (uncommitted working tree)
**Verdict:** **PASS** (all 3 remaining findings from `MAATRAM_PRIORITY_0_2_INDEPENDENT_VERIFICATION_REPORT.md` resolved and verified)

---

## 1. Exact Files Changed

- `server/src/workers/report_export_worker.py`: Updated `process_by_id()` to accept `session_factory`, close the claim session immediately after claiming `PENDING`, and delegate to `process_job(None, claimed_job, session_factory=session_factory)`.
- `server/src/api/v1/reports.py`: Updated `trigger_report_export()` and `retry_report_export()` to pass `session_factory=AsyncSessionLocal` (or `None` when `get_db` is overridden by in-memory SQLite test fixtures) to `report_export_worker.process_by_id`.
- `server/src/services/report_service.py`: Added top-level `_mp_generate_excel_worker()` and refactored `build_excel_bytes()` to run Excel workbook generation inside a terminable `multiprocessing.get_context("spawn")` subprocess (`terminate()` / `kill()` on timeout or cancellation).
- `server/src/core/config.py`: Added `Field(gt=0)` validation on all 5 `REPORT_EXPORT_*` numeric settings and `validate_report_export_settings` (`REPORT_EXPORT_HEARTBEAT_SECONDS < REPORT_EXPORT_LEASE_SECONDS`).
- `server/tests/test_priority0_2_1_worker_safety.py`: New unit, subprocess-timeout, and isolated PostgreSQL 18 concurrency tests.

---

## 2. Root Causes & Fixes

### BUG-01: `process_by_id()` Execution Path
- **Root Cause**: `process_by_id()` previously called `process_job(db, job)` without `session_factory`, so `BackgroundTasks`-triggered exports did not run `_heartbeat_loop()` and kept the claim `AsyncSession` open until completion.
- **Fix**: `process_by_id()` now claims the `PENDING` row with `SELECT ... FOR UPDATE SKIP LOCKED`, commits, closes the claim session in `finally`, and delegates to `process_job(None, claimed_job, session_factory=session_factory)`. In production (`reports.py`), `session_factory=AsyncSessionLocal` is passed whenever `get_db` is not overridden, ensuring active heartbeat renewal, DB connection release before workbook generation, and race-free locking against `_run_report_export_worker_loop()`.

### BUG-02: Actual Export Duration Enforcement
- **Root Cause**: `asyncio.wait_for()` over `asyncio.to_thread()` cancelled only the coroutine, leaving the underlying `ThreadPoolExecutor` thread running `openpyxl` until completion.
- **Fix**: `ReportService.build_excel_bytes()` now executes `_mp_generate_excel_worker()` in an isolated `multiprocessing.get_context("spawn")` child process communicating over a one-way `Pipe`. When `asyncio.wait_for(..., timeout=self.max_duration_seconds)` or `lost_lease_event` cancels `build_excel_bytes()`, the `except BaseException:` / `finally:` handler calls `proc.terminate()` (and `proc.kill()` if needed), immediately terminating the OS process and freeing CPU/RAM. Ownership-checked `_publish_failed()` records `FAILED` with `artifact_bytes = None`.

### BUG-03: Export Configuration Validation
- **Root Cause**: `REPORT_EXPORT_*` settings in `server/src/core/config.py` had no Pydantic bounds or cross-field validation.
- **Fix**: Added `Field(gt=0)` on `REPORT_EXPORT_MAX_ROWS`, `REPORT_EXPORT_MAX_BYTES`, `REPORT_EXPORT_MAX_DURATION_SECONDS`, `REPORT_EXPORT_LEASE_SECONDS`, and `REPORT_EXPORT_HEARTBEAT_SECONDS`, plus `@model_validator(mode="after")` enforcing `REPORT_EXPORT_HEARTBEAT_SECONDS < REPORT_EXPORT_LEASE_SECONDS`. Defaults remain unchanged (`50000`, `25 MiB`, `300.0s`, `120s`, `30.0s`).

---

## 3. Exact Test Commands & Results

1. **Isolated Local PostgreSQL 18 Concurrency & Worker Safety (`127.0.0.1:5433/maatram_p021`)**:
   - Setup: Fresh `initdb` cluster + `alembic upgrade head` (`97bb517503d6 -> ... -> b2c3d4e5f6a7`) with `DATABASE_URL` and `DIRECT_URL` both pointing to `127.0.0.1:5433/maatram_p021`.
   - Command: `cd server; $env:MAATRAM_TEST_PG_URL="postgresql+asyncpg://postgres@127.0.0.1:5433/maatram_p021"; ..\.venv\Scripts\python.exe -m pytest tests/test_priority0_2_1_worker_safety.py tests/test_priority0_2_worker_safety.py tests/test_priority0_1_reliability.py -k "postgres" -o log_cli=false -q`
   - Result: **3 passed, 6 deselected** (`test_postgres_process_by_id_heartbeat_db_release_and_loop_concurrency`, `test_postgres_lease_heartbeat_stale_worker_prevention_and_short_tx`, `test_postgres_real_concurrency_export_claim_dedup_and_attendance_award`).

2. **Full Priority 0 / 0.1 / 0.2 / 0.2.1 & Regression Suite**:
   - Command: `cd server; ..\.venv\Scripts\python.exe -m pytest tests/test_priority0_correctness.py tests/test_priority0_1_reliability.py tests/test_priority0_2_worker_safety.py tests/test_priority0_2_1_worker_safety.py tests/test_badge_e2e_triggers.py tests/test_year_filter_and_notification_e2e.py tests/test_notifications.py -o log_cli=false -q`
   - Result: **31 passed, 3 skipped** (the 3 skipped cases are the 3 PostgreSQL-only integration tests verified in Test 1 above).
   - Post-`# noqa: N802` re-run of `tests/test_priority0_2_1_worker_safety.py`: **2 passed, 1 skipped** (`test_export_config_validation_rules` and `test_subprocess_timeout_terminates_worker_and_leaves_no_artifact` passed).

3. **Ruff Linter**:
   - Command: `cd server; ..\.venv\Scripts\ruff.exe check src/core/config.py src/services/report_service.py src/workers/report_export_worker.py src/api/v1/reports.py src/main.py tests/test_priority0_correctness.py tests/test_priority0_1_reliability.py tests/test_priority0_2_worker_safety.py tests/test_priority0_2_1_worker_safety.py`
   - Result: **All checks passed!** (`0` errors).

---

## 4. Remaining Limitations

- **Subprocess Spawn Overhead & Pickling**: Using `multiprocessing.get_context("spawn")` for `build_excel_bytes()` incurs ~0.3–0.5s subprocess startup overhead per export and pickles `data_rows` (up to `50,000` rows) across the `Pipe`.
- **Phase 1 Read Duration**: `collect_report_rows()` runs before `asyncio.wait_for(..., timeout=self.max_duration_seconds)` starts, so `max_duration_seconds` bounds workbook generation specifically rather than total SQL pagination time.

---

## 5. Production & Change-Control Confirmation

- No production database or Supabase instance was modified (`MAATRAM_TEST_PG_URL` and `alembic` targeted only the temporary isolated local PostgreSQL 18 cluster on port `5433`, which was stopped and deleted after testing).
- No commits, pushes, or deployments were performed.
