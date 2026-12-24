# MAATRAM — P1.5 NOTIFICATION PERFORMANCE REPORT

**Branch:** `fix/priority-0-correctness-repair`

## 1. Unread Count & Inbox Optimization

- **Database**: Added partial index `ix_notifications_user_unread_only` on `notifications (user_id) WHERE is_read = false` (`server/alembic/versions/c3d4e5f6a7b8_p1_performance_indexes.py`), accelerating `NotificationRepository.count_unread()` and unread inbox pagination.
- **Baseline Measurement** (isolated PostgreSQL 18):
  - `GET /api/v1/notifications/unread-count`: **3 SQL queries**, **7.33 ms** p50, **19 bytes** payload.
  - `GET /api/v1/notifications?page=1&limit=20`: **5 SQL queries**, **9.63 ms** p50, **7,126 bytes** payload.
- **Frontend Polling**: `web/src/lib/api-client.ts` caches `/unread-count` with a 15s TTL and deduplicates concurrent in-flight GETs across components.

## 2. Transactional Outbox & Delivery Guarantees

- Inspected `server/src/main.py` (`_run_outbox_worker_loop`: 3s poll interval, `batch_size=10`, `recover_expired_leases`) and `server/src/workers/outbox_worker.py`.
- Preserved all existing delivery guarantees: SHA-256 push idempotency keys, permanent FCM token deactivation -> `DEAD_LETTER`, transient exponential backoff retries, and `FOR UPDATE SKIP LOCKED` worker claiming.
- No real push notifications or emails were sent during testing.
