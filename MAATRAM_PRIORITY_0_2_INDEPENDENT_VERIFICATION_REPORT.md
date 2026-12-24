# MAATRAM — PRIORITY 0.2 INDEPENDENT VERIFICATION REPORT

**Branch:** `fix/priority-0-correctness-repair` (strictly read-only verification; uncommitted working tree preserved)
**Scope:** Independent engineering audit of Priority 0.2 worker lease safety, export resource limits, database transaction boundaries, isolated PostgreSQL 18 concurrency tests, and Priority 0 / 0.1 / 0.2 regression suites.

---

## 1. Worker Lease Safety

| Check | Verdict | Source & Line References | Independent Engineering Assessment |
|---|---|---|---|
| Heartbeat renews the lease at the configured interval | **PASS** (for loop-claimed jobs) / **PARTIAL** (for `process_by_id`) | `server/src/workers/report_export_worker.py` (`_heartbeat_loop` L122-138, `renew_lease` L106-119, `process_job` L226-229, `process_by_id` L364-403) | `_heartbeat_loop` renews `locked_at` every `heartbeat_interval_seconds` (30s default) via `renew_lease` when `session_factory` is passed (`_run_report_export_worker_loop` in `main.py` L61-63). Verified on PostgreSQL 18 (`test_postgres_lease_heartbeat_stale_worker_prevention_and_short_tx`). **Gap**: `process_by_id()` calls `process_job(db, job)` without `session_factory`, so `BackgroundTasks`-dispatched jobs do not run `_heartbeat_loop`. |
| Heartbeat stops cleanly after job completion or failure | **PASS** | `server/src/workers/report_export_worker.py` L245-249 | `finally:` block cancels `hb_task` and awaits `CancelledError` via `contextlib.suppress(asyncio.CancelledError)` on both success and failure/timeout paths. |
| Worker that loses ownership cannot publish results | **PASS** | `server/src/workers/report_export_worker.py` (`_publish_completed` L140-163, `_publish_failed` L165-184, `process_job` L235-236, L253-270) | `_publish_completed` and `_publish_failed` both require `WHERE id = :id AND worker_id = :self AND status = 'PROCESSING'`. Verified on PostgreSQL 18: Worker A's late finish returned `False` and did not overwrite Worker B's `COMPLETED` artifact. |
| Worker A cannot overwrite Worker B's status, artifact, error, or metadata | **PASS** | `server/src/workers/report_export_worker.py` L140-184, L273-282 | Verified on PostgreSQL 18: after Worker A's 1s lease expired and Worker B claimed/completed the job, Worker A's late return (`stale_a.xlsx`, `STALE-WORKER-A-BYTES`, `999`) failed the conditional `UPDATE` (`rowcount == 0`) and left Worker B's row intact. Also, `LeaseLostError` skips `_publish_failed`. |
| Lease expiry and recovery work correctly | **PASS** | `server/src/workers/report_export_worker.py` (`recover_expired_leases` L294-335, `claim_batch` L58-104) | Expired `PROCESSING` jobs (`locked_at < now - lease_timeout_seconds`) are requeued to `PENDING` when `attempts < max_attempts`, or transitioned to `FAILED` (`artifact_bytes = NULL`) when `attempts >= max_attempts`. |
| Multiple workers can process different jobs concurrently | **PASS** | `server/src/workers/report_export_worker.py` (`claim_batch` L70-81) | `SELECT ... FOR UPDATE SKIP LOCKED` allows concurrent workers to claim distinct `PENDING` jobs without blocking each other (verified via `test_postgres_real_concurrency_export_claim_dedup_and_attendance_award`). |
| Database failures during heartbeat do not silently permit stale publishing | **PASS** | `server/src/workers/report_export_worker.py` L137-138, L148-153 | `_heartbeat_loop` logs transient DB errors and retries on the next tick without false-failing the job; if the lease actually expired on the DB side, `_publish_completed` / `_publish_failed` still reject stale writes via `WHERE worker_id = :self AND status = 'PROCESSING'`. |

---

## 2. Export Resource Limits

| Check | Verdict | Source & Line References | Independent Engineering Assessment |
|---|---|---|---|
| Maximum row limit is enforced without silently truncating records | **PASS** | `server/src/services/report_service.py` (`_collect_all_pages` L114-141, `collect_report_rows` L396-590) | `_collect_all_pages` checks `res.total > max_rows` and `len(all_items) > max_rows`, raising `DomainException` (`REPORT_EXPORT_MAX_ROWS_EXCEEDED`, HTTP 422) immediately rather than truncating. |
| Maximum artifact size is enforced | **PASS** | `server/src/services/report_service.py` (`build_excel_bytes` L592-607) | Checks `len(file_bytes) > max_bytes` and raises `DomainException` (`REPORT_EXPORT_MAX_BYTES_EXCEEDED`, HTTP 422). Tested in `test_resource_limits_row_bytes_and_duration` (`max_bytes=100`). |
| Maximum duration is enforced during the export lifecycle | **PARTIAL** | `server/src/workers/report_export_worker.py` L239-245; `server/src/services/report_service.py` L57-83, L599 | **Important finding**: `asyncio.wait_for(_build_with_lease_check(), timeout=self.max_duration_seconds)` cancels the *coroutine* and transitions the DB row to `FAILED`, **but** `build_excel_bytes()` runs `_generate_excel_bytes()` via `asyncio.to_thread()`. Python's `ThreadPoolExecutor` thread cannot be interrupted by `asyncio.wait_for` cancellation: if `_generate_excel_bytes()` is still executing in the OS thread when timeout fires, that thread continues running until `wb.save(stream)` finishes, consuming CPU and memory before its return value is discarded. Additionally, `collect_report_rows()` (Phase 1) is outside the `asyncio.wait_for` block. |
| Failed exports do not retain partial artifacts | **PASS** | `server/src/workers/report_export_worker.py` L176-180, L337-349 | `_publish_failed()` explicitly sets `artifact_bytes=None` and `cleanup_expired_artifacts()` sweeps any `FAILED` rows with non-null `artifact_bytes`. Verified in `test_resource_limits_row_bytes_and_duration`. |
| Resource-limit failures produce useful error messages | **PASS** | `server/src/services/report_service.py` L123-135, L601-604; `server/src/workers/report_export_worker.py` L243-245 | Error messages clearly state the exceeded threshold (`max_rows`, `max_bytes`, `max_duration_seconds`) and are persisted in `error_message` (truncated to 1000 chars). |
| Large exports do not cause uncontrolled memory consumption | **PARTIAL** | `server/src/services/report_service.py` L57-83, L121-140, L599 | `max_rows` (default `50,000`) and `max_bytes` (`25 MiB`) bound scale, **but** `collect_report_rows()` materializes all `data_rows` in Python lists and `_generate_excel_bytes()` uses standard `openpyxl.Workbook()` (not `write_only=True`), holding full cell DOM + `BytesIO` + `bytes` simultaneously in memory until `build_excel_bytes()` completes. |
| Configuration values are validated and have safe defaults | **PARTIAL** | `server/src/core/config.py` L252-257 | Defaults are safe (`50000` rows, `25 MiB`, `300.0s`, `120s` lease, `30.0s` heartbeat), **but** `config.py` uses plain `int`/`float` annotations without `Field(gt=0)` or `@field_validator` checks to reject invalid non-positive overrides (e.g., `REPORT_EXPORT_LEASE_SECONDS <= 0`) at startup. |

---

## 3. Database Transaction Boundaries

| Check | Verdict | Source & Line References | Independent Engineering Assessment |
|---|---|---|---|
| Paginated database reads use a short-lived session | **PASS** (worker loop) / **PARTIAL** (`process_by_id`) | `server/src/workers/report_export_worker.py` L213-224, L364-403; `server/src/main.py` L61-63 | When `session_factory=AsyncSessionLocal` is passed (`_run_report_export_worker_loop`), `read_db` is opened, commits, and closes **before** `build_excel_bytes()` starts. In `process_by_id()`, `db` is committed after `collect_report_rows()` (ending the transaction), though the same `AsyncSession` wrapper remains open until `gen.aclose()` in `finally`. |
| Workbook generation runs without holding a database connection or transaction | **PASS** (worker loop) / **PARTIAL** (`process_by_id`) | `server/src/workers/report_export_worker.py` L213-268 | With `session_factory`, `read_db` is closed before `build_excel_bytes()` and `pub_db` is opened only after `build_excel_bytes()` returns; zero DB connections are held during `openpyxl` execution. |
| Publishing uses a separate short-lived transaction | **PASS** | `server/src/workers/report_export_worker.py` L140-184, L256-267 | `_publish_completed()` and `_publish_failed()` execute a single conditional `UPDATE` and commit immediately in `pub_db` / `fail_db`. |
| Worker ownership is checked during publishing | **PASS** | `server/src/workers/report_export_worker.py` L148-152, L171-175 | Both `_publish_completed` and `_publish_failed` filter on `id == export_id AND worker_id == self.worker_id AND status == 'PROCESSING'`. |
| Failed jobs roll back safely | **PASS** | `server/src/workers/report_export_worker.py` L273-282 | Failures during `read_db` exit the `async with` context (rolling back any uncommitted read state), and `_publish_failed()` opens a clean `fail_db` session to record `FAILED`. |
| No database session leaks occur | **PASS** | `server/src/workers/report_export_worker.py` L129, L214, L257, L278, L398-402 | All sessions are managed via `async with session_factory()` or `try ... finally: await gen.aclose()`. |

---

## 4. Isolated PostgreSQL 18 Concurrency Tests

- **Environment**: Freshly initialized isolated PostgreSQL 18 cluster (`scratch/pgdata-p02-verify-5433`, port `5433`, database `maatram_p02_verify`, `DATABASE_URL` and `DIRECT_URL` overridden to `postgresql+asyncpg://postgres@127.0.0.1:5433/maatram_p02_verify`; Supabase never touched).
- **Migration Setup**: `alembic upgrade head` (`97bb517503d6 -> ... -> b2c3d4e5f6a7`) succeeded cleanly.
- **Command**:
  `cd server; $env:MAATRAM_TEST_PG_URL="postgresql+asyncpg://postgres@127.0.0.1:5433/maatram_p02_verify"; ..\.venv\Scripts\python.exe -m pytest tests/test_priority0_2_worker_safety.py tests/test_priority0_1_reliability.py -k "postgres" -o log_cli=false -q`
- **Result**: **2 passed, 4 deselected** (`0` failures).
  - `test_postgres_lease_heartbeat_stale_worker_prevention_and_short_tx`: **PASS** — verified heartbeat keeping a 1.4s export alive past a 1s lease (`recover_expired_leases()` returned `0`), expired lease recovery by Worker B, and Worker A's stale finish returning `False` without overwriting Worker B's `COMPLETED` artifact.
  - `test_postgres_real_concurrency_export_claim_dedup_and_attendance_award`: **PASS** — verified concurrent `create_or_get_active_export()` deduplication, concurrent `FOR UPDATE SKIP LOCKED` single-winner claim, and concurrent `correct_attendance()` producing exactly 1 `EVENT_COMPLETION` row and `12.00` net points.

---

## 5. Regression Verification

1. **Pytest Suite (SQLite + ASGI)**:
   - **Command**:
     `cd server; ..\.venv\Scripts\python.exe -m pytest tests/test_priority0_correctness.py tests/test_priority0_1_reliability.py tests/test_priority0_2_worker_safety.py tests/test_badge_e2e_triggers.py tests/test_year_filter_and_notification_e2e.py tests/test_notifications.py -o log_cli=false -q`
   - **Result**: **29 passed, 2 skipped, 0 failed**.
     - *Skipped (2)*: `test_postgres_real_concurrency_export_claim_dedup_and_attendance_award` and `test_postgres_lease_heartbeat_stale_worker_prevention_and_short_tx` (intentionally gated on `MAATRAM_TEST_PG_URL` and independently verified `2/2` passing in Section 4).
     - *Note on Priority 0 test compatibility*: `tests/test_priority0_correctness.py` (`test_bug03_async_report_export_lifecycle_download_and_failure_retry`, L506) was updated during Priority 0.2 from mocking `_build_excel_payload` to mocking `build_excel_bytes` because `ReportExportWorker.process_job()` now calls `collect_report_rows` + `build_excel_bytes`.
2. **Ruff Linter**:
   - **Command**:
     `cd server; ..\.venv\Scripts\ruff.exe check src/core/config.py src/services/report_service.py src/workers/report_export_worker.py src/main.py tests/test_priority0_correctness.py tests/test_priority0_1_reliability.py tests/test_priority0_2_worker_safety.py`
   - **Result**: **All checks passed!** (`0` errors).

---

## 6. Remaining Race Conditions & Failure Scenarios

1. **Non-interruptible `asyncio.to_thread()` on Timeout**: When `REPORT_EXPORT_MAX_DURATION_SECONDS` expires, `asyncio.wait_for()` cancels the awaiting coroutine and marks the DB job `FAILED`, but the underlying `openpyxl` thread continues running in `ThreadPoolExecutor` until completion, temporarily retaining CPU/RAM.
2. **`process_by_id()` Without `session_factory`**: Immediate `BackgroundTasks`-triggered exports via `process_by_id()` (`report_export_worker.py:364-403`) do not receive `session_factory`, so they neither run `_heartbeat_loop()` nor fully close the DB session before `build_excel_bytes()`. Any such job exceeding 120s falls back to lease recovery by `_run_report_export_worker_loop()`.
3. **Unvalidated Config Bounds**: Non-positive values in `.env` for `REPORT_EXPORT_*` settings are not rejected by Pydantic validators in `config.py`.
4. **No Regressions Observed**: All 29 SQLite/ASGI tests and both isolated PostgreSQL 18 integration tests pass with zero failures.
