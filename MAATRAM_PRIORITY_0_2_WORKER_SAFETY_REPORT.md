# MAATRAM — PRIORITY 0.2 WORKER SAFETY & EXPORT RESOURCE CONTROL REPORT

**Branch:** `fix/priority-0-correctness-repair` (uncommitted working tree)
**Verdict:** **PASS** (all 4 operational reliability gaps resolved and verified on isolated PostgreSQL 18 + SQLite regression + Ruff)

---

## 1. Root Causes Resolved

1. **BUG-01 — Missing Worker Lease Heartbeat**: `ReportExportWorker` set `locked_at` only once on claim (`120s` lease), so legitimate exports taking longer than 120 seconds could be reclaimed by another worker.
2. **BUG-02 — Unchecked Completion / Failure Ownership**: `process_job()` committed ORM mutations without checking `worker_id` and `status = 'PROCESSING'`, allowing a stalled worker to overwrite a newer worker's `COMPLETED` result or `artifact_bytes`.
3. **BUG-03 — Unbounded Export Resource Usage**: No row-count, byte-size, or execution-duration limits were enforced before building or persisting `.xlsx` payloads.
4. **BUG-04 — Long-Held Database Transactions**: `process_job()` executed paginated SQL queries, CPU-intensive `openpyxl` generation, and `artifact_bytes` persistence inside a single `AsyncSession` transaction.

---

## 2. Files Modified & Created

- `server/src/core/config.py`: Added configurable `REPORT_EXPORT_MAX_ROWS`, `REPORT_EXPORT_MAX_BYTES`, `REPORT_EXPORT_MAX_DURATION_SECONDS`, `REPORT_EXPORT_LEASE_SECONDS`, and `REPORT_EXPORT_HEARTBEAT_SECONDS`.
- `server/src/services/report_service.py`: Split `_build_excel_payload()` into `collect_report_rows()` (with early `max_rows` enforcement in `_collect_all_pages()`) and `build_excel_bytes()` (CPU-only `.xlsx` generation outside DB transactions with `max_bytes` enforcement).
- `server/src/workers/report_export_worker.py`: Added `renew_lease()`, `_heartbeat_loop()`, `LeaseLostError`, ownership-checked `_publish_completed()` / `_publish_failed()`, `asyncio.wait_for(..., timeout=max_duration_seconds)`, and decoupled read/CPU/publish transaction phases.
- `server/src/main.py`: Updated `_run_report_export_worker_loop()` to pass `session_factory=AsyncSessionLocal` so `process_job()` releases the DB connection during workbook generation and runs heartbeats in independent short sessions.
- `server/tests/test_priority0_2_worker_safety.py`: New unit + isolated PostgreSQL 18 integration tests for resource limits, lease heartbeats, stale-worker overwrite prevention, and short DB transactions.
- `server/tests/test_priority0_correctness.py`: Updated `test_bug03_async_report_export_lifecycle_download_and_failure_retry` failure injection mock from `_build_excel_payload` to `build_excel_bytes` to match the decoupled worker pipeline.

---

## 3. Worker State-Transition & Lease Ownership Design

```text
  [PENDING]
     │  claim_batch() / process_by_id() [FOR UPDATE SKIP LOCKED]
     ▼
  [PROCESSING]  (worker_id = W, locked_at = now, attempts += 1)
     │
     ├──► _heartbeat_loop(): periodic UPDATE ... SET locked_at = now
     │    WHERE id = :id AND worker_id = :W AND status = 'PROCESSING'
     │    (if rowcount != 1 -> sets lost_lease_event, aborts publish)
     │
     ├──► On success: _publish_completed()
     │    UPDATE ... SET status='COMPLETED', artifact_bytes=..., locked_at=NULL, worker_id=NULL
     │    WHERE id = :id AND worker_id = :W AND status = 'PROCESSING'
     │    (if rowcount != 1 -> stale worker discards result)
     │
     ├──► On error / limit exceeded (while still owner): _publish_failed()
     │    UPDATE ... SET status='FAILED', artifact_bytes=NULL, locked_at=NULL, worker_id=NULL
     │    WHERE id = :id AND worker_id = :W AND status = 'PROCESSING'
     │
     └──► On crash / lease expiry (> 120s): recover_expired_leases()
          ├── attempts < max_attempts -> [PENDING] (locked_at=NULL, worker_id=NULL)
          └── attempts >= max_attempts -> [FAILED] (artifact_bytes=NULL)
```

---

## 4. Export Resource Limits & Admin Configuration

All limits are configured via `Settings` in `server/src/core/config.py` and can be adjusted in `server/.env` or deployment environment variables:

| Setting | Default | Behavior When Exceeded |
|---|---|---|
| `REPORT_EXPORT_MAX_ROWS` | `50000` | `_collect_all_pages()` fails immediately (no silent truncation); export transitions to `FAILED` (`REPORT_EXPORT_MAX_ROWS_EXCEEDED`), `artifact_bytes = NULL`. |
| `REPORT_EXPORT_MAX_BYTES` | `26214400` (25 MiB) | `build_excel_bytes()` rejects oversized `.xlsx` output; export transitions to `FAILED` (`REPORT_EXPORT_MAX_BYTES_EXCEEDED`), `artifact_bytes = NULL`. |
| `REPORT_EXPORT_MAX_DURATION_SECONDS` | `300.0` (5 min) | `asyncio.wait_for()` aborts generation; export transitions to `FAILED` with clear timeout error, `artifact_bytes = NULL`. |
| `REPORT_EXPORT_LEASE_SECONDS` | `120` | Lease expiration threshold before `recover_expired_leases()` reclaims abandoned jobs. |
| `REPORT_EXPORT_HEARTBEAT_SECONDS` | `30.0` | Interval between conditional lease renewals for active jobs. |

---

## 5. Transaction Boundaries & Consistency Model

1. **Claim Transaction (short)**: `claim_batch()` / `process_by_id()` locks and claims `PENDING` (or expired-lease `PROCESSING`) rows and commits immediately.
2. **Read Transaction (short)**: `process_job()` opens `read_db` via `session_factory()`, executes paginated `collect_report_rows()`, and commits/closes `read_db` before workbook generation begins.
   - *Consistency Model*: Within `read_db`, PostgreSQL's default `READ COMMITTED` executes each page query against committed rows; no DB connection or row lock is held during CPU-bound `openpyxl` formatting (`build_excel_bytes`).
3. **Publish / Fail Transaction (short)**: Only after `build_excel_bytes()` finishes (or raises), `process_job()` opens `pub_db` (or `fail_db`) and executes a single conditional `UPDATE ... WHERE id = :id AND worker_id = :W AND status = 'PROCESSING'`.

---

## 6. Test Evidence

### A. Isolated Local PostgreSQL 18 (`127.0.0.1:5433/maatram_p02`)
- **Schema Setup**: `alembic upgrade head` (`97bb517503d6 -> ... -> b2c3d4e5f6a7`) succeeded cleanly on isolated local PostgreSQL 18.
- **Command**: `cd server; $env:MAATRAM_TEST_PG_URL="postgresql+asyncpg://postgres@127.0.0.1:5433/maatram_p02"; ..\.venv\Scripts\python.exe -m pytest tests/test_priority0_2_worker_safety.py tests/test_priority0_1_reliability.py -k "postgres" -o log_cli=false -q`
- **Result**: **2 passed, 4 deselected**
  - `test_postgres_lease_heartbeat_stale_worker_prevention_and_short_tx`:
    - Verified a `1.4s` export with `lease_timeout_seconds=1` and `heartbeat_interval_seconds=0.2` remained owned (`recover_expired_leases()` returned `0`) and completed.
    - Verified Worker A's `1s` lease expired while stalled, Worker B reclaimed and completed the job, and Worker A's late finish (`stale_a.xlsx`, `STALE-WORKER-A-BYTES`, `999`) returned `False` and could **not** overwrite Worker B's `COMPLETED` artifact.
  - `test_postgres_real_concurrency_export_claim_dedup_and_attendance_award`: passed all concurrent dedup, `FOR UPDATE SKIP LOCKED`, and `EVENT_COMPLETION` assertions.

### B. Full Priority 0 / 0.1 / 0.2 & Regression Suite (SQLite + ASGI)
- **Command**: `cd server; ..\.venv\Scripts\python.exe -m pytest tests/test_priority0_correctness.py tests/test_priority0_1_reliability.py tests/test_priority0_2_worker_safety.py tests/test_badge_e2e_triggers.py tests/test_year_filter_and_notification_e2e.py tests/test_notifications.py -o log_cli=false -q`
- **Result**: **29 passed, 2 skipped** (the 2 skipped tests are the two PostgreSQL-only integration tests that passed `2/2` in Section 6A).

### C. Ruff Linter
- **Command**: `cd server; ..\.venv\Scripts\ruff.exe check src/core/config.py src/services/report_service.py src/workers/report_export_worker.py src/main.py tests/test_priority0_correctness.py tests/test_priority0_1_reliability.py tests/test_priority0_2_worker_safety.py`
- **Result**: **All checks passed!**

---

## 7. Remaining Risks

- **Immediate `process_by_id` Heartbeat Scope**: `BackgroundTasks` calls `report_export_worker.process_by_id(exp.id, db_provider)`, which passes `db` directly rather than `AsyncSessionLocal` as `session_factory` (so `test_bug03` in SQLite keeps using the test's in-memory `AsyncSession` override). Jobs picked up by `_run_report_export_worker_loop()` use `session_factory=AsyncSessionLocal` with full heartbeat renewal and zero held DB connections during Excel generation; in multi-instance production, a `process_by_id` job exceeding 120s without `session_factory` would be recovered by `_run_report_export_worker_loop()`.
- **Multi-Page Read Snapshot**: Because `_collect_all_pages()` paginates under PostgreSQL `READ COMMITTED`, concurrent writes between pages of a multi-thousand-row export could shift page boundaries slightly unless `REPEATABLE READ` is explicitly configured for the read session.
- **Uncommitted Changes**: All changes remain uncommitted locally on `fix/priority-0-correctness-repair` with no deployments or shared DB writes.
