# MAATRAM — PRIORITY 0 INDEPENDENT VERIFICATION REPORT

**Branch Verified:** `fix/priority-0-correctness-repair` (read-only verification; zero application code modified)  
**Date:** 2026-12-24 (IST / Asia/Kolkata)  
**Overall Assessment:** Core Priority 0 fixes pass their primary workflows, with **real concurrency, durability, and edge-case limitations** documented below.

---

## 1. Attendance and Points (`BUG-01`)

**Relevant Code:** `AttendanceService.correct_attendance()` in [attendance_service.py](file:///c:/Users/Logesh/Documents/Maatram_Gamification/server/src/services/attendance_service.py#L311-L525)

| Check | Status | Expected | Actual | Evidence / Remaining Defect |
|---|---|---|---|---|
| `INCOMPLETE` -> `COMPLETED` correction awards points | **PASS** | `60` mins -> `COMPLETED`, `12.00` pts (`10` event + `2` hr) | `COMPLETED`, `60` mins, `12.00` pts (`EVENT_COMPLETION`) | `pytest tests/test_priority0_correctness.py` (`test_bug01_...`) |
| Repeated corrections produce correct net ledger totals | **PASS** | `60 -> 120 -> 90` mins -> `13.00` net pts across 3 append-only rows | `12.00 -> 14.00 -> 13.00` (`1 EVENT_COMPLETION` + `2 COMPENSATION_REVERSAL`) | `test_bug01_incomplete_attendance_correction_and_repeated_adjustments` |
| Repeated identical corrections do not duplicate awards | **PASS** | Two sequential `60` min corrections -> `1` ledger row, `12.00` pts | `[200, 200]`, `tx_count=1`, `total_points=12.00` | Standalone probe `IST_AND_SEQ` |
| Concurrent correction requests cannot award points twice | **FAIL** | Only 1 `EVENT_COMPLETION` row even under concurrent `POST /correct` | **MEDIUM/HIGH DEFECT:** Under SQLite (no `SELECT ... FOR UPDATE` row lock) `asyncio.gather` inserted `2` `EVENT_COMPLETION` rows, causing a subsequent `correct_attendance()` call to raise `sqlalchemy.exc.MultipleResultsFound` at `attendance_service.py:411`. PostgreSQL row-locks `attendance_records`, but `point_transactions` lacks a DB partial unique index on `(event_id, volunteer_profile_id) WHERE transaction_type = 'EVENT_COMPLETION'`. | Standalone concurrency probe (`MultipleResultsFound`) |
| Invalid attendance corrections are rejected | **PASS** | `check_out < check_in` rejected | `422` (Pydantic validation) / `400 INVALID_CHECKOUT_TIME` | `test_bug01_...` |
| Audit logs accurately capture each correction | **PASS** | `ATTENDANCE_CORRECTED` + ledger audit logs persisted | `3` `ATTENDANCE_CORRECTED` rows + `POINT_LEDGER_CORRECTION_AWARD` + `COMPENSATION_REVERSAL` audits | `test_bug01_...` |
| Achievement evaluation is idempotent | **PASS** | Re-evaluating across 3 corrections creates no duplicate badges/notifications | `2` earned (`BDG-01`, `BDG-02`), `2` notifications total | `test_bug01_...` |
| `cycle_year` follows `Asia/Kolkata` boundaries | **PASS** | `2025-12-31T19:00:00Z` (`2026-01-01T00:30:00+05:30` IST) -> `2026` | `cycle_years: [2026]` | Standalone probe `IST_AND_SEQ` |

---

## 2. Excel Exports (`BUG-02`)

**Relevant Code:** `ReportService._collect_all_pages()`, `_build_excel_payload()`, `export_report_to_excel()` in [report_service.py](file:///c:/Users/Logesh/Documents/Maatram_Gamification/server/src/services/report_service.py)

| Check | Status | Expected | Actual | Evidence / Remaining Defect |
|---|---|---|---|---|
| All 6 report types paginate without 100-row truncation | **PASS** | `105` / `210` rows exported completely for all 6 types | `STUDENT_CONTRIBUTIONS`: 105, `ALUMNI_CONTRIBUTIONS`: 105, `ALUMNI_CONSISTENCY`: 105, `INACTIVE_VOLUNTEERS`: 210, `INTERVIEW_AVAILABILITY`: 105, `ORGANISATION_CONTRIBUTIONS`: 105 | `test_bug02_excel_export_all_six_paths_no_truncation_101_to_2000` |
| Large datasets (`2,000` and `5,000` rows), duplicates, missing rows, memory | **PASS** | Exact row counts, 0 duplicates, 0 missing, bounded memory | `2,000` rows: `2000` exported; `5,002` DB students -> `5002` exported rows, `5002` unique IDs, peak traced memory **`21.55 MB`** | Standalone `tracemalloc` + `openpyxl` verification |
| Date filters and optional thresholds respected | **NOT VERIFIED** (in runtime test; **PASS** by code inspection) | `start_date`/`end_date`/`threshold_days` forwarded from `params` | `_build_excel_payload` parses `start_date`/`from_date`, `end_date`/`to_date`, and `threshold_days` and passes them to `get_*_report()`. Note: **LOW/MEDIUM LIMITATION** — `export_report_to_excel` still materializes all `data_rows` in Python memory before writing via standard `openpyxl.Workbook()` rather than `write_only=True` streaming; fine at 5k rows (`21.55 MB`), would grow linearly at 100k+ rows. | Code inspection of `report_service.py` |

---

## 3. Async Report Exports (`BUG-03`)

**Relevant Code:** `trigger_report_export()`, `get_report_export_status()`, `download_report_export()`, `retry_report_export()` in [reports.py](file:///c:/Users/Logesh/Documents/Maatram_Gamification/server/src/api/v1/reports.py), `process_async_export_job()` in [report_service.py](file:///c:/Users/Logesh/Documents/Maatram_Gamification/server/src/services/report_service.py)

| Check | Status | Expected | Actual | Evidence / Remaining Defect |
|---|---|---|---|---|
| `PENDING -> PROCESSING -> COMPLETED` & real `.xlsx` download | **PASS** | Initial `202 PENDING`, transitions to `COMPLETED` with file & `record_count` | Initial `status="PENDING"`, `record_count=0`, `download_url=None`; status becomes `COMPLETED`, `record_count=1`, download returns valid `.xlsx` | `test_bug03_async_report_export_lifecycle_download_and_failure_retry` |
| Failure transitions to `FAILED` with error info & blocks download | **PASS** | Worker error -> `FAILED`, `error_message` populated, download `409` | `status="FAILED"`, `error_message="Simulated disk error"`, download `409` | `test_bug03_...` |
| Retry recovers failed export without inconsistent artifacts | **PASS** | `POST /exports/{id}/retry` -> `COMPLETED` with real file | `retry` -> `202`, status becomes `COMPLETED`, `record_count=1` | `test_bug03_...` |
| Download authorization prevents cross-user access | **PASS (Volunteer blocked)** / **LIMITATION (Cross-Admin)** | Volunteers `403`; check cross-admin behavior | Volunteer receives `403`. **LOW LIMITATION:** Any `ADMIN`/`SUPER_ADMIN` (`adm2`) receives `200` on `adm1`'s export (role-scoped, not creator-scoped). | Standalone probe (`vol=403`, `adm2=200`) |
| Concurrent identical requests do not create duplicate active jobs | **FAIL** | `asyncio.gather` of two identical `POST /export` requests returns same `export_id` | **MEDIUM DEFECT:** `bug03_concurrent_export_ids_equal = false` (race condition between `find_active_duplicate_export()` and `create_report_export()` before commit creates two active jobs). | Standalone concurrency probe |
| FastAPI `BackgroundTasks` durability & stuck `PROCESSING` recovery | **FAIL (Expected Limitation)** | Unfinished `PROCESSING` jobs recover after server restart | **HIGH ARCHITECTURAL LIMITATION:** FastAPI `BackgroundTasks` runs in-process and is lost on process restart/crash. A simulated stuck `PROCESSING` job remained `PROCESSING` on `GET /exports/{id}`, and `POST /exports/{id}/retry` returned `202` with `status="PROCESSING"` without re-running it (because `retry_report_export` treats `PENDING`/`PROCESSING` as active). | Standalone durability probe (`stuck_processing_retry_status: "PROCESSING"`) |
| Artifact storage, retention, and cleanup | **LIMITATION** | Shared persistent storage + scheduled expired-file cleanup | **MEDIUM LIMITATION:** Files are written to local `tempfile.gettempdir()/maatram_report_exports/{id}.xlsx` (not shared across multiple workers/containers, ephemeral on PaaS restarts), and no background cleanup job removes expired `.xlsx` files on disk (`expires_at` is only checked on download). | Code inspection (`get_export_dir()` in `report_service.py`) |

---

## 4. Recommended Events (`BUG-04`)

**Relevant Code:** [recommended-events-section.tsx](file:///c:/Users/Logesh/Documents/Maatram_Gamification/web/src/components/volunteer/dashboard/recommended-events-section.tsx), [dashboard/page.tsx](file:///c:/Users/Logesh/Documents/Maatram_Gamification/web/src/app/volunteer/dashboard/page.tsx)

| Check | Status | Expected | Actual | Evidence |
|---|---|---|---|---|
| Multiple live events (Desktop `1280x800`) | **PASS** | Displays real 2026 events only; zero hardcoded cards | Rendered `IV Live STEM Workshop` & `IV Online Career Panel` | [IV-01_recommended_events_desktop.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/priority0-verification/IV-01_recommended_events_desktop.png) |
| Mobile layout (`390x844`) | **PASS** | Cards stack cleanly with zero horizontal overflow | Clean single-column vertical stack | [IV-02_recommended_events_mobile.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/priority0-verification/IV-02_recommended_events_mobile.png) |
| Year switch (`2025` -> 0 events) | **PASS** | Genuine empty state, zero fabricated cards | `No upcoming opportunities available` + `Browse All Events ->` | [IV-03_recommended_events_2025_empty.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/priority0-verification/IV-03_recommended_events_2025_empty.png) |
| Single live event (1 event) | **NOT VERIFIED** (in browser; **PASS** by code inspection) | `(events || []).slice(0, 2)` renders 1 card | Code maps `events.slice(0, 2)` without `>= 2` threshold | Code inspection (`recommended-events-section.tsx`) |
| Loading skeleton, API failure & Retry | **NOT VERIFIED** (in browser; **PASS** by code inspection) | Loading skeleton on `isLoading`; error card + `Retry` on `eventsError` | `dashboard/page.tsx` sets `eventsError` on `rejected` and passes `onRetry` | Code inspection (`dashboard/page.tsx`, `recommended-events-section.tsx`) |

---

## 5. Summary of Remaining Defects Found

1. **HIGH — Non-durable `BackgroundTasks` for Async Exports**: Unfinished `PROCESSING` jobs are orphaned on server restart and cannot be retried via `/exports/{id}/retry` while stuck in `PROCESSING`. (Needs a DB-backed worker or stale-`PROCESSING` timeout recovery.)
2. **MEDIUM — Ephemeral Local Export Storage & No Disk Cleanup**: Local `tempfile.gettempdir()` is not shared across multi-instance deployments and expired `.xlsx` files are never purged from disk.
3. **MEDIUM — Concurrent `POST /reports/export` Duplicate Race**: Two simultaneous identical requests can both pass `find_active_duplicate_export()` before commit and create two jobs.
4. **MEDIUM — Missing DB Partial Unique Index on `EVENT_COMPLETION` in `point_transactions`**: Under non-locking backends (SQLite) or bypassed locks, concurrent corrections can insert duplicate `EVENT_COMPLETION` rows and trigger `MultipleResultsFound` in `correct_attendance()`.
5. **LOW — Cross-Admin Export Access**: Any `ADMIN`/`SUPER_ADMIN` can download another admin's export (`200 OK`), whereas volunteers are blocked (`403`).
