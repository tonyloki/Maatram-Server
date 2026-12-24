# MAATRAM — P2.3 ADMIN OPERATIONS, NOTIFICATION & OUTBOX MONITORING REPORT

**Branch:** `fix/priority-0-correctness-repair`  
**Status:** CLOSED

---

## 1. Phase 1 — Backend Capability Audit

Inspected `server/src/api/v1/admin.py`, `server/src/api/v1/health.py`, `server/src/api/v1/notifications.py`, `server/src/schemas/notification.py`, `server/src/schemas/health.py`, `server/src/services/notification_service.py`, `server/src/repositories/notification_repo.py`, `server/src/models/communications.py`, and `server/src/workers/outbox_worker.py`.

### Verified Existing Backend Contract (No New APIs Needed)

1. **`GET /api/v1/health`** (Public health probe)
   - **Response:** `{ status, version, environment, timestamp, database: { connected, dialect, latency_ms, error } }`
2. **`GET /api/v1/admin/outbox/jobs`** (`ADMIN` | `SUPER_ADMIN`)
   - **Query params:** `status` (`PENDING | PROCESSING | SENT | FAILED | DEAD_LETTER`), `channel` (`EMAIL | PUSH`), `page` (`>= 1`), `limit` (`1..100`)
   - **Response:** `OutboxJobListResponse` (`items`, `total`, `page`, `limit`, `total_pages`)
3. **`GET /api/v1/admin/outbox/dead-letter`** (`SUPER_ADMIN` only; returns `403` for `ADMIN`)
   - **Query params:** `page` (`>= 1`), `limit` (`1..100`)
   - **Response:** `OutboxJobListResponse` filtered to `status="DEAD_LETTER"`
4. **`POST /api/v1/admin/outbox/jobs/{job_id}/retry`** (alias `POST /api/v1/admin/outbox/{job_id}/requeue`, `ADMIN` | `SUPER_ADMIN`, CSRF-protected)
   - **Rules:** Only `FAILED` or `DEAD_LETTER` jobs can be requeued; `[Permanent FCM token error]` returns `400 PERMANENT_FAILURE_NOT_RETRYABLE`. Records an immutable `AuditLog` entry.
   - **Response:** `{ job_id, status, message }`

### Unavailable Backend Telemetry (Explicitly Disclosed in UI)
- Background worker process heartbeat/uptime %, delivery-rate time-series charts, and date-range query parameters on `/admin/outbox/jobs` are not exposed by the backend and are not fabricated.

---

## 2. Files Changed

1. **`web/src/app/admin/operations/page.tsx`**
   - Replaced the `redirect("/admin/dashboard")` stub with the full **Operations & Outbox Monitoring** workspace:
     - Auth-hydration skeleton (`isLoading` from `useAuth`) and `ADMIN`/`SUPER_ADMIN` role gate.
     - **Live Operational Status** card (`GET /api/v1/health`).
     - **Telemetry Availability** boundary card distinguishing Live, Historical, and Unavailable metrics.
     - **Outbox Summary Cards** (`Pending`, `Processing`, `Sent`, `Failed`, `Dead Letter`, `Email Jobs`, `Push Jobs`) computed from real API totals.
     - **Outbox Jobs Table** with `All Outbox Jobs` and `Dead-Letter Queue (Super Admin)` tabs, `status` and `channel` filters, pagination (`Previous` / `Next`), recipient masking (`maskRecipient`), inspect modal with payload redaction (`sanitizePayload` redacting `otp`, `token`, `password`, `secret`, etc. as `***REDACTED***`), and duplicate-click-guarded Retry confirmation for retryable jobs (disabled on `[Permanent FCM token error]`).
2. **`web/src/components/navigation/admin-sidebar.tsx`**
   - Added **Operations** (`/admin/operations`) navigation item.
3. **`web/src/app/admin/settings/page.tsx`**
   - Added **Live Operational Health** snapshot (`GET /api/v1/health`), **Read-Only Configuration Policy** notice explaining that runtime policy editing is unavailable from the web UI, and a direct link to `/admin/operations`.

---

## 3. Automated Checks & Verification Evidence

### 3.1 Frontend Typecheck & Lint
- `cd web; npm run typecheck` → **0 errors**
- `cd web; npm run lint` → **0 errors** (45 pre-existing warnings in unrelated files)

### 3.2 Backend Notification & Outbox Tests
- `cd server; .venv\Scripts\pytest.exe tests/test_notifications.py -q` → **10 passed** (in 18.80s)

### 3.3 Authenticated Browser Verification (Isolated PostgreSQL 18 + FastAPI + Next.js)
- **Environment:** Isolated PostgreSQL 18 on port `5433`, FastAPI `uvicorn` on `127.0.0.1:8000`, Next.js dev server on `127.0.0.1:13000`. Live Supabase untouched.
- **Observed Results:**
  - `superadmin@test.com` on `/admin/operations`: Live `/health` (`HEALTHY`, DB `Connected`), masked recipients (`vo***@example.com`, `fcm_to…9999`), permanent FCM error job had no Retry button, transient `DEAD_LETTER` job had Retry button.
  - Inspect modal on `otp_verification`: `"otp": "***REDACTED***"`.
  - Retry confirmation on transient `DEAD_LETTER` job: returned `"Outbox job successfully requeued to PENDING."` and updated counts immediately.
  - `Dead-Letter Queue` tab: loaded `DEAD_LETTER` jobs for `SUPER_ADMIN`.
  - `/admin/settings`: showed live `/health` status, Read-Only Configuration Policy notice, and `Open Operations & Outbox` link.
  - `admin@test.com` (`ADMIN`): `All Outbox Jobs` loaded `5` records; clicking `Dead-Letter Queue (Super Admin)` returned `403` and cleanly displayed `"Super Administrator privileges are required to inspect the /admin/outbox/dead-letter queue."`.
- **Screenshots:**
  - Inspect Modal: `C:/Users/Logesh/.gemini/antigravity/brain/2a87d890-faf2-46b8-8ca4-a43c8d899b2f/p2_3_inspect_modal.png`
  - `/admin/operations`: `C:/Users/Logesh/.gemini/antigravity/brain/61cb2fc0-d26c-4aa1-8cde-acb8913e4ab8/.system_generated/steps/105/media_0.png`
  - `/admin/settings`: `C:/Users/Logesh/.gemini/antigravity/brain/61cb2fc0-d26c-4aa1-8cde-acb8913e4ab8/.system_generated/steps/135/media_0.png`

---

## 4. Known Limitations & Working-Tree Confirmation

- Background worker process heartbeat/uptime % and delivery-rate trend charts remain unavailable because no backend telemetry endpoint exists for them.
- All temporary PostgreSQL 18, FastAPI, and Next.js processes and temp data directories were stopped and cleaned up.
- Existing uncommitted changes on `fix/priority-0-correctness-repair` were preserved; no commits, pushes, merges, deployments, or production database writes were performed.
