# MAATRAM — PRIORITY 0.1 FINAL SAFETY AUDIT

**Branch:** `fix/priority-0-correctness-repair` (read-only audit, uncommitted working tree)
**Audit Mode:** Read-only inspection of source code, execution logs, Alembic state, and test evidence. No application code was modified, no migrations were executed, and no commits/pushes/deployments were performed.

---

## 1. Migration Target Investigation

| Check | Status | Evidence & Findings |
|---|---|---|
| Exact host and database name used by initial command | **PASS** | `server/.env` (`settings.DIRECT_URL`) resolves to host `aws-0-eu-west-1.pooler.supabase.com`, port `5432`, database `postgres`, with `ENVIRONMENT=development` (credentials redacted). |
| Target classification (production / staging / isolated local) | **UNKNOWN** | The target was **not** isolated local PostgreSQL — it was the shared cloud-hosted Supabase instance (`aws-0-eu-west-1.pooler.supabase.com`, db `postgres`). While `server/.env` sets `ENVIRONMENT=development`, local repository files cannot confirm whether that Supabase database is also used by a live staging/production deployment. **Manual database-owner verification is required.** |
| Whether migration `b2c3d4e5f6a7` was actually applied | **PASS** | `task-31260.log` records: `INFO [alembic.runtime.migration] Running upgrade a1b2c3d4e5f6 -> b2c3d4e5f6a7, Add durable report export columns, active-job unique index, and EVENT_COMPLETION partial unique index.` |
| Current Alembic revision on that database | **PASS** | Read-only `alembic.exe current` against `settings.DIRECT_URL` returned `b2c3d4e5f6a7 (head)`. |
| Whether any production schema or data was changed | **UNKNOWN** | The `b2c3d4e5f6a7` schema upgrade (10 additive columns on `report_exports` + 3 indexes) **was** applied to the `public` schema of `aws-0-eu-west-1.pooler.supabase.com/postgres` (the subsequent `downgrade -1` was blocked by `alembic/env.py` Rule 2 before modifying anything). No table rows were deleted or modified, but whether that database serves production traffic is **UNKNOWN** locally and requires database-owner confirmation. |

---

## 2. Export Worker Reliability (`ReportExportWorker` & `main.py`)

| Check | Status | Evidence & Findings |
|---|---|---|
| Lease renewal for long-running jobs | **FAIL** | `ReportExportWorker` (`server/src/workers/report_export_worker.py`) sets `locked_at = now` once on claim (`DEFAULT_EXPORT_LEASE_SECONDS = 120`) and does **not** renew/heartbeat `locked_at` while `_build_excel_payload()` runs. A job exceeding 120 seconds can be reclaimed by another worker. |
| Worker identity and ownership checks | **FAIL** | `worker_id` is written on claim (`claim_batch` / `process_by_id`), but `process_job()` commits ORM attribute updates directly (`await db.commit()`) without a conditional `WHERE worker_id = :self_worker_id AND status = 'PROCESSING'` guard. |
| Prevention of stale workers overwriting newer results | **FAIL** | Because `process_job()` lacks an ownership-checked conditional `UPDATE`, a stalled worker whose >120s lease was reclaimed by Worker B can overwrite Worker B's newer `status`/`artifact_bytes` upon late completion. |
| Expired lease recovery | **PASS** | `recover_expired_leases()` requeues `PROCESSING` jobs where `locked_at IS NULL OR locked_at < now - 120s` and `attempts < max_attempts` back to `PENDING` (clearing `locked_at` and `worker_id`). |
| Maximum attempts and terminal failure handling | **PASS** | When `attempts >= max_attempts` (default `3`) and the lease expires, `recover_expired_leases()` and `claim_batch()` transition the job to `FAILED`, null `artifact_bytes`/`locked_at`/`worker_id`, and record an error message. |
| Multi-instance worker behavior | **FAIL** | Initial claiming uses `SELECT ... FOR UPDATE SKIP LOCKED` (verified concurrently on PostgreSQL 18), preventing duplicate claims of `PENDING` jobs. However, without lease renewal + ownership-checked writes, multi-instance workers cannot safely isolate jobs exceeding 120 seconds. |
| Graceful application shutdown | **PASS** | `lifespan` in `server/src/main.py` cancels `export_worker_task`, awaits `CancelledError`, and calls `close_db_connections()`. In-flight jobs interrupted at shutdown recover via lease expiration after 120s. |
| Cleanup safety during active downloads | **PASS** | `cleanup_expired_artifacts()` only nulls `artifact_bytes` when `expires_at < now OR status = 'FAILED'`. Concurrent `download_report_export()` reads are isolated by PostgreSQL MVCC. |

---

## 3. Export Artifact Storage (`report_exports.artifact_bytes`)

| Check | Status | Evidence & Findings |
|---|---|---|
| BYTEA storage growth implications | **PASS** | `artifact_bytes` (`LargeBinary`/`BYTEA`) stores `.xlsx` payloads in PostgreSQL instead of `tempfile.gettempdir()`, and `cleanup_expired_artifacts()` nulls `artifact_bytes` after `expires_at` or on `FAILED` jobs (relying on PostgreSQL `autovacuum` to reclaim dead TOAST space). |
| Maximum export size | **FAIL** | Neither `ReportService._build_excel_payload()` nor `ReportExportWorker.process_job()` enforces a maximum byte size or row-count ceiling before persisting `artifact_bytes` or buffering `Response(content=exp.artifact_bytes)` in API memory. |
| Database transaction duration during artifact writes | **FAIL** | `process_job()` executes DB queries, Excel workbook generation (`asyncio.to_thread`), and `artifact_bytes` persistence within a single `AsyncSession` transaction before `await db.commit()`, holding a DB connection open throughout export generation. |
| Expiration and cleanup behavior | **PASS** | `_run_report_export_worker_loop()` runs `cleanup_expired_artifacts()` every 3s to purge expired/failed `artifact_bytes`; `download_report_export()` also purges expired `artifact_bytes` and returns HTTP `410` (`REPORT_EXPORT_EXPIRED`). |
| Concurrent download and cleanup safety | **PASS** | PostgreSQL MVCC prevents torn reads when `cleanup_expired_artifacts()` nulls `artifact_bytes` concurrently with an active `SELECT` in `download_report_export()`. |
| Authenticated access across multiple API instances | **PASS** | Artifacts reside in PostgreSQL (`report_exports.artifact_bytes`) with no local disk dependency and no public URLs; all download/status/retry routes enforce `require_role("ADMIN", "SUPER_ADMIN")` and `_ensure_export_access()`. |

---

## 4. Database Constraints (`b2c3d4e5f6a7`)

| Check | Status | Evidence & Findings |
|---|---|---|
| `uq_report_exports_active_request` predicate, columns & null handling | **PASS** | Unique index on `(requested_by_user_id, report_type, request_hash)` with `WHERE status IN ('PENDING', 'PROCESSING') AND request_hash IS NOT NULL`. Excludes legacy `NULL` hashes and terminal (`COMPLETED`, `FAILED`) rows so retries and new runs are not blocked. |
| `uq_point_transactions_event_completion` predicate, columns & null handling | **PASS** | Unique index on `(event_id, volunteer_profile_id)` with `WHERE transaction_type = 'EVENT_COMPLETION' AND event_id IS NOT NULL`. Excludes `COMPENSATION_REVERSAL`, `MANUAL_ADJUSTMENT`, and `ACHIEVEMENT_BONUS` rows, preserving the append-only ledger. |
| Compatibility with existing data | **PASS** | Both partial unique indexes created without conflict on isolated PostgreSQL 18 (`maatram_p01`) and on `aws-0-eu-west-1.pooler.supabase.com/postgres` (`b2c3d4e5f6a7`). |

---

## 5. Test Evidence Classification

| Evidence Category | Observed Results | Scope & Limitations |
|---|---|---|
| **SQLite tests** | **28 passed, 1 skipped** (`tests/test_priority0_correctness.py`, `tests/test_priority0_1_reliability.py`, `tests/test_badge_e2e_triggers.py`, `tests/test_year_filter_and_notification_e2e.py`, `tests/test_notifications.py`) | Exercises FastAPI routes, RBAC (`ADMIN` creator-only vs `SUPER_ADMIN` vs `VOLUNTEER`), `202` retry, `410` expired download, lease recovery, and badge/year-filter flows in SQLite. Does not exercise PostgreSQL `FOR UPDATE SKIP LOCKED`. |
| **PostgreSQL integration tests** | **1 passed** (`test_postgres_real_concurrency_export_claim_dedup_and_attendance_award` on isolated local PostgreSQL 18 `127.0.0.1:5433/maatram_p01`) + Alembic `upgrade head` -> `downgrade -1` -> `upgrade head` passed | Proved real PostgreSQL `FOR UPDATE SKIP LOCKED` single-winner claim, `uq_report_exports_active_request` concurrent dedup, and `uq_point_transactions_event_completion` concurrent attendance-correction safety. |
| **Unit / API tests** | Covered within the 28 passing tests above (`test_bug01_and_bug02_export_lease_recovery_retry_and_db_artifact_cleanup`, `test_bug03_duplicate_and_distinct_parameter_exports`, `test_bug05_cross_admin_export_authorization`) | Uses mocked `process_by_id` on retry endpoint tests to isolate API queueing from background execution. |
| **Code inspection only** | Multi-instance API horizontal download serving, PostgreSQL TOAST/autovacuum behavior on `BYTEA`, `process_job()` lack of lease renewal and ownership-checked `UPDATE`, and unbounded export size | Not load-tested or chaos-tested across multiple running API processes. |
| **Unverified production behavior** | Live production/staging DB usage of `aws-0-eu-west-1.pooler.supabase.com`, exports exceeding 120s under production data volumes, and real FCM/SMTP delivery | Cannot be verified from local read-only audit; requires database-owner confirmation and staging load testing. |

---

## 6. Overall Audit Conclusion

- **Core Concurrency & Authorization Fixes**: **PASS** (`uq_report_exports_active_request`, `uq_point_transactions_event_completion`, `FOR UPDATE SKIP LOCKED` claiming, expired-lease recovery, and `_ensure_export_access()`).
- **Remaining Operational Risks Found by Audit (FAIL)**:
  1. No lease renewal / heartbeat or `worker_id` ownership check in `ReportExportWorker.process_job()` for jobs exceeding 120 seconds.
  2. No maximum export size / row cap before storing `artifact_bytes` in PostgreSQL `BYTEA`, and DB transaction/connection is held open throughout Excel generation.
- **Migration Target Governance (UNKNOWN)**:
  - `b2c3d4e5f6a7` was applied to `aws-0-eu-west-1.pooler.supabase.com/postgres` (`ENVIRONMENT=development` in `.env`); database-owner confirmation is required to verify whether that instance is strictly development or shared with staging/production.
- **Production Readiness**: **Not claimed** pending remediation of the >120s worker lease/ownership gap, export size bounds, and database-owner sign-off on the Supabase target.
