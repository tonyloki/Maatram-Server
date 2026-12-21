# Maatram Volunteering & Gamification Portal — Production Operations Runbook

## 1. Environment Variables (No Secrets)
- **Database**: `DATABASE_URL` (pooled asyncpg URL), `DIRECT_URL` (direct PostgreSQL URL for Alembic & advisory locks).
- **Auth & Security**: `SECRET_KEY`, `ENVIRONMENT` (`production` / `staging`), `CORS_ORIGINS`, `CSRF_COOKIE_SECURE=true`.
- **Outbox & Providers**: `OUTBOX_LEASE_TIMEOUT_SECONDS` (default `120`), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `EMAIL_FROM_ADDRESS`, `FIREBASE_CREDENTIALS_PATH`.
- **Frontend (`web/`)**: `NEXT_PUBLIC_API_URL` (FastAPI `/api/v1` base URL), `NEXT_PUBLIC_API_TIMEOUT_MS`.

## 2. PostgreSQL Migration & Rollback Procedure
1. **Pre-Migration Backup**: Take a Supabase/PostgreSQL snapshot before applying DDL changes.
2. **Apply Migrations**:
   ```bash
   cd server
   alembic upgrade head
   ```
3. **Verify**: Check `SELECT version_num FROM alembic_version;` (`f1a2b3c4d5e6`) and `SELECT COUNT(*) FROM achievement_definitions WHERE is_active = true;` (`19`).
4. **Rollback Policy**: Never run `alembic downgrade` against production `public` schema (`alembic/env.py` blocks it). Restore from the pre-migration snapshot or deploy a forward-fix migration.

## 3. Automated Scheduler Monitoring (`BDG-10` & `BDG-11`)
- `BadgePeriodScheduler` runs in FastAPI lifespan (`_run_badge_scheduler_loop`, every `300s`) using PostgreSQL advisory lock `88421011` (`pg_try_advisory_xact_lock`).
- **Verify Runs**: Query `audit_logs` where `action IN ('BADGE_PERIOD_SCHEDULER_RUN', 'BADGE_PERIOD_SCHEDULER_ERROR')`.
- **Manual Fallback**: Authorized admins can run `POST /api/v1/admin/achievements/evaluate-period` via `/admin/achievements` for finalized `MONTH` (`YYYY-MM`) or `QUARTER` (`YYYY-Qn`) periods.

## 4. Transactional Outbox & Dead-Letter Inspection
- `OutboxWorker` runs in FastAPI lifespan (`_run_outbox_worker_loop`, every `3s`) with `SELECT ... FOR UPDATE SKIP LOCKED` and lease recovery (`recover_expired_leases`).
- **Inspect Failed / Dead-Letter Jobs**: `GET /api/v1/admin/outbox/jobs?status=DEAD_LETTER` or `GET /api/v1/admin/outbox/dead-letter`.
- **Retry Policy**:
  - Transient errors (`SMTP timeout`, FCM `UNAVAILABLE`) use exponential backoff (`min(3600, 30 * 2^(attempts-1))`) up to `max_retries=3`.
  - Permanent FCM errors (`token_invalid=True`) deactivate `DeviceToken`, move immediately to `DEAD_LETTER`, and **cannot** be retried via `POST /api/v1/admin/outbox/jobs/{job_id}/retry` (`400 PERMANENT_FAILURE_NOT_RETRYABLE`).
- **At-Least-Once Limitation**: If a worker crashes after external provider send and before DB commit, lease expiration causes re-delivery.

## 5. Badge Revocation Procedure
- Navigate to `/admin/achievements` -> **Award History & Revocation**, click **Revoke**, and supply a mandatory reason (`>= 5` characters).
- Backend persists `status='REVOKED'`, `revoked_at`, `revocation_reason`, and an immutable `AuditLog` entry. Revoked one-time awards are not re-granted on routine re-evaluation.

## 6. Provider & Web Deployment Notes
- **Gmail SMTP**: Configure App Password / SMTP relay credentials via environment variables; `mask_email()` prevents PII/secret exposure in logs.
- **Firebase FCM**: Mount service account JSON at `FIREBASE_CREDENTIALS_PATH`.
- **Admin & Volunteer Web (`web/`)**: Deploy Next.js (`npm run build && npm run start`) with HTTPS, `NEXT_PUBLIC_API_URL` pointing to FastAPI, and matching `CORS_ORIGINS` allowing credentials (`HttpOnly` cookies + `X-CSRF-Token`).
