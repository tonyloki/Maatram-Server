# Maatram Digital Badge & Achievement System — Final Production-Readiness Audit & Hardening Report

**Date**: 2026-12-21  
**Baseline Commit**: `6b6dfdd` (on `main`) + uncommitted hardening changes  
**Repository**: `https://github.com/tonyloki/Maatram-Server`  

---

## 1. Executive Verdict
**Verdict**: **VERIFIED BACKEND & MOBILE CORE (Admin Web UI & Live Provider Delivery Remain External Dependencies)**

Both transactional outbox hardening items (full SHA-256 `fcm_token` idempotency keys and immediate `DEAD_LETTER` handling for permanent `token_invalid` FCM errors) and isolated PostgreSQL 18 verification (Alembic `upgrade`/`downgrade`/`upgrade`, schema constraints, `SELECT ... FOR UPDATE SKIP LOCKED`, and `uq_volunteer_achievement_period` concurrency) are now **verified**.

---

## 2. Exact Changed Files (Uncommitted Local Changes)

- `server/src/services/achievement_engine.py`: Replaced `fcm_token[:24]` with `hashlib.sha256(fcm_token.encode("utf-8")).hexdigest()` in `_notify_badge_unlocked()` idempotency keys (`badge_push_{defn.id}_{user_id}_{evaluation_period}_{token_hash}`).
- `server/src/workers/outbox_worker.py`: Updated `OutboxWorker.process_job()` so `push_res.token_invalid == True` deactivates `DeviceToken` (`is_active=False`), sets `permanent_failure=True`, transitions the job immediately to `DEAD_LETTER` with `last_error="[Permanent FCM token error] ..."`, and skips retries, while transient errors continue using exponential backoff (`min(3600, 30 * 2^(attempts-1))`) until `max_retries=3` exhaustion (`DEAD_LETTER`).
- `server/tests/test_badge_e2e_triggers.py`: Added 3 tests:
  - `test_e2e_badge_push_idempotency_key_handles_shared_24_char_prefix`
  - `test_e2e_outbox_permanent_fcm_token_error_dead_letters_without_retry`
  - `test_e2e_outbox_transient_error_backoff_and_retry_exhaustion_dead_letter`
- `docs/audits/badge-system/FINAL_PRODUCTION_READINESS_AUDIT.md`: Updated with PostgreSQL 18 verification and hardening results.

---

## 3. Outbox Idempotency & Retry Behavior

1. **Idempotency Keys**: `badge_push_{defn.id}_{user_id}_{evaluation_period}_{sha256(fcm_token)}` guarantees per-user, per-badge, per-evaluation-period, and per-device uniqueness without 24-character prefix collisions.
2. **Permanent FCM Errors (`token_invalid=True`)**: `FCMClient.classify_error()` classifies confirmed unregistration/missing-token errors (`UNREGISTERED`, `REGISTRATION_TOKEN_NOT_REGISTERED`, `INVALID_REGISTRATION_TOKEN`, etc.) as `token_invalid=True`. `OutboxWorker.process_job()` deactivates `DeviceToken`, marks the job `DEAD_LETTER` immediately (0 retries), preserves `[Permanent FCM token error] <msg>` in `last_error`, and archives `CommunicationLog(status="FAILED")`.
3. **Transient FCM Errors (`token_invalid=False`)**: Network/quota/unavailable errors mark the job `FAILED` with exponential backoff (`30s`, `60s`, `120s`, ..., capped at `3600s`) until `attempts >= 4 or attempts > max_retries` transitions it to `DEAD_LETTER`.
4. **Concurrency & Crash Recovery**: `claim_batch()` uses PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED` with `worker_id` + `locked_at` leases; `recover_expired_leases()` reclaims abandoned `PROCESSING` jobs (at-least-once delivery semantics if a worker crashes after FCM send and before DB commit).

---

## 4. PostgreSQL 18 Integration Results (Isolated Instance on Port `5433`)

Executed against a disposable local PostgreSQL 18.4 instance (`postgresql+asyncpg://maatram:maatram_test@127.0.0.1:5433/maatram_test`, stopped and removed after testing; **live Supabase was never written to**):

| Check | Command / Target | Result |
| :--- | :--- | :--- |
| Target Verification | `settings.DATABASE_URL` & `settings.DIRECT_URL` check | **PASS** (`127.0.0.1:5433/maatram_test`) |
| Alembic `upgrade head` | `alembic upgrade head` | **PASS** (`97bb517503d6 -> c8e1f42a9012 -> e4f5a6b7c8d9 -> f1a2b3c4d5e6`) |
| Schema & Constraints (`psql`) | `volunteer_achievements`, `communication_jobs` | **PASS** (`uq_volunteer_achievement_period`, `chk_volunteer_achievements_status`, `communication_jobs_idempotency_key_key`, `chk_comm_jobs_channel`, `chk_comm_jobs_status` present) |
| Alembic `downgrade -1` & re-`upgrade head` | `ALLOW_DESTRUCTIVE_MIGRATION=true` | **PASS** (`f1a2b3c4d5e6 -> e4f5a6b7c8d9 -> f1a2b3c4d5e6`) |
| Concurrency Suites | `pytest tests/test_concurrency.py tests/test_concurrency_group5.py -q` | **6 passed** (25.62s) |
| Badge Concurrency & Outbox `SKIP LOCKED` | 2-session `asyncio.gather` + `OutboxWorker` `pg-w1`/`pg-w2` + `token_invalid=True` | **PASS** (`PG_BADGE_AND_OUTBOX_VERIFIED_OK`: 19 active badges seeded, 1 award + 1 PUSH job under concurrency, `w2` skipped `w1`-locked row, `token_invalid=True` -> `DEAD_LETTER` + `DeviceToken.is_active=False`) |
| Isolated Schema Script | `tests/test_isolated_migrations.py` | **FAIL** (`AssertionError: alembic_version table missing in isolated schema` `test_migration_sandbox`; direct `alembic upgrade/downgrade/upgrade` against isolated DB `127.0.0.1:5433` passed) |

---

## 5. Regression Verification Results

| Suite / Tool | Command | Result |
| :--- | :--- | :--- |
| Focused Backend Badge, Outbox & Notification Tests | `cd server; ..\.venv\Scripts\python.exe -m pytest tests/test_badge_e2e_triggers.py tests/test_digital_badges.py tests/test_notifications.py -q` | **30 passed** (87.24s) |
| Ruff (modified Python files) | `cd server; ..\.venv\Scripts\python.exe -m ruff check src/services/achievement_engine.py src/workers/outbox_worker.py tests/test_badge_e2e_triggers.py` | **All checks passed** |
| Flutter Badge & Deep-Link Tests | `cd mobile; flutter test test/digital_badges_test.dart` | **8 passed** |
| Flutter Web Production Build | `cd mobile; flutter build web --no-pub` | **PASS** (`Built build\web`, 206.7s) |
| Legacy Regressions (Preserved, Unchanged) | Backend `tests/test_sprint1_acceptance.py::test_volunteer_application_journeys`; Flutter `test/audit/phase4_all_38_screens_capture_test.dart`, `test/gamification/phase4_gamification_test.dart` | **Pre-existing failures preserved** (`841e19e` pending-login `200` vs `403`; `b990245` `getAchievements()` mock signature mismatch) |

---

## 6. Verified vs. Unverified vs. Blocked Status

- **Verified**:
  - All 19 mentor-specified badges, original 3D PNG artwork, and real-workflow triggers (`30/30` focused backend tests, `8/8` Flutter badge/deep-link tests).
  - Transactional outbox SHA-256 idempotency keys, permanent `token_invalid` `DEAD_LETTER` handling, transient exponential backoff, and retry exhaustion.
  - Isolated PostgreSQL 18 Alembic `upgrade`/`downgrade`/`upgrade`, constraints, `SKIP LOCKED`, and `uq_volunteer_achievement_period` concurrency (`6/6` concurrency tests + `PG_BADGE_AND_OUTBOX_VERIFIED_OK`).
  - Flutter Web production build (`Built build\web`).
- **Unverified (Live External Providers / Known Limitations)**:
  - Live Firebase FCM push delivery and live SMTP email delivery (intentionally mocked during tests).
  - `test_isolated_migrations.py` `test_migration_sandbox` multi-schema isolation script (`alembic_version` lookup in `test_migration_sandbox`).
  - Automated cron/scheduler for `BDG-10` / `BDG-11` (operated via documented manual Admin API runbook).
- **Blocked**:
  - **Admin Web Badge Management UI**: `web/` was deleted from this repository prior to these sessions (`40d8982` was last commit with `web/`), and no separate Maatram Admin Web repository exists on disk. All 5 backend admin endpoints (`/api/v1/admin/achievements*`) are implemented and verified.
