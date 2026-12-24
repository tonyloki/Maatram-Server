# MAATRAM — PRIORITY 1 BASELINE PERFORMANCE REPORT

**Branch:** `fix/priority-0-correctness-repair`
**Baseline Environment:** Isolated local PostgreSQL 18 (`127.0.0.1:5433/maatram_p1_bench`) seeded with 120 volunteers, 25 events, 450 registrations, 450 attendance records, 450 point transactions, 19 badge definitions, and 50 notifications. Measured via ASGI `AsyncClient` + SQLAlchemy cursor instrumentation (`scratch/p1_baseline_benchmark.py`).

---

## 1. Backend Endpoint Baseline Measurements

| Endpoint | Status | p50 (ms) | Max (ms) | SQL Queries | SQL p50 (ms) | Payload (bytes) | Cache Behaviour | Identified Bottleneck | Recommended Optimization | Expected Improvement |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| `GET /api/v1/users/me` | 200 | 6.75 | 7.01 | 2 | 1.19 | 292 | None (`ENABLE_IN_MEMORY_CACHE=False`) | Session + user lookup per request | Keep lean; no N+1 | Maintain <= 2 queries |
| `GET /api/v1/volunteers/me` | 200 | 11.12 | 11.45 | 7 | 2.66 | 1030 | None | Loads user, profile, and subtype/media relationships separately | Consolidate/trim unused eager loads | 7 -> 3-4 queries |
| `GET /api/v1/gamification/summary/me` | 200 | 11.60 | 11.95 | 7 | 3.33 | 186 | None | Multiple separate queries for rank, totals, and counts | Aggregate & cache year-scoped summary | 7 -> 3-4 queries |
| `GET /api/v1/events` | 200 | 9.87 | 10.33 | 5 | 2.18 | 4654 | Cache disabled by default | Auth + events + count + registration counts | Enable safe short-TTL listing cache / composite indexes | Lower DB load under concurrency |
| `GET /api/v1/events/{id}` | 200 | 9.10 | 9.58 | 5 | 2.06 | 703 | Cache disabled by default | Auth + event + registration status counts | Cache public event metadata | Lower DB reads |
| `GET /api/v1/registrations/me` | 200 | 15.98 | 22.41 | 10 | 4.75 | 2899 | None | Repeated / cascading relationship loads | Explicit `selectinload` / projection | 10 -> 4-5 queries |
| `GET /api/v1/events/{id}/attendance` | 200 | 22.21 | 24.34 | 11 | 5.95 | 20022 | None | Loads profile + subtype tables (`Student`/`Alumni`/`Employee`) & `User` separately | Explicit `selectinload` / slim projection | 11 -> 4-5 queries |
| `GET /api/v1/notifications` | 200 | 9.63 | 9.73 | 5 | 2.02 | 7126 | None | Full list + `COUNT(*)` on every poll | Composite index + slim polling | Faster pagination |
| `GET /api/v1/notifications/unread-count` | 200 | 7.33 | 7.77 | 3 | 1.17 | 19 | None | Polled every 15s on web | Covering partial index on `(user_id) WHERE is_read = false` | Sub-ms count |
| `GET /api/v1/gamification/leaderboard` | 200 | 10.81 | 12.86 | 4 | 2.97 | 97 | Cache disabled by default | Full aggregation + separate `COUNT(*)` | Window function / short-TTL year-aware cache | Faster ranking at scale |
| `GET /api/v1/gamification/achievements/me` | 200 | **44.59** | **47.93** | **36** | **14.90** | **13541** | None | **Critical N+1 / per-badge evaluation on GET**: loops all 19 badges executing separate metric & upsert queries on every read | Separate read-only progress computation using bulk grouped queries; do not write/evaluate on GET | **36 -> ~6-8 queries (~75% reduction)** |
| `GET /api/v1/gamification/ledger/me` | 200 | 10.27 | 10.90 | 6 | 2.52 | 1353 | None | Auth + profile + ledger + count | Composite index `(volunteer_profile_id, cycle_year, created_at)` | Faster ledger pagination |
| `GET /api/v1/reports/volunteer-stats` | 200 | 11.35 | 12.17 | 5 | 2.83 | 103 | None | Writes an `audit_logs` row on GET | Keep audit where required; optimize aggregate SQL | Lower write contention |
| `GET /api/v1/reports/inactive-volunteers` | 200 | 11.97 | 13.86 | 4 | 3.29 | 79 | None | Full scan / `MAX(created_at)` aggregation across volunteers | Composite index on `point_transactions` & `attendance_records` | Faster cutoff filtering |
| `POST /api/v1/auth/login` | 200 | 120.3 | 120.3 | NOT MEASURED | NOT MEASURED | NOT MEASURED | None | Argon2id password verification (intentional security cost) | Keep Argon2id; ensure session insert is indexed | N/A |
| `GET /api/v1/admin/dashboard` | NOT MEASURED | NOT MEASURED | NOT MEASURED | NOT MEASURED | NOT MEASURED | NOT MEASURED | None | Audited in P1.1/P1.4 | Measure in P1.1/P1.4 | Faster admin overview |
| `POST /api/v1/registrations/events/{id}/register` | NOT MEASURED | NOT MEASURED | NOT MEASURED | NOT MEASURED | NOT MEASURED | NOT MEASURED | None | Audited in P1.1/P1.7 | Load tested in P1.7 | Safe under burst |

---

## 2. Frontend & Mobile Baseline Findings

- **Volunteer Web (`web/src/app/volunteer/dashboard/page.tsx`)**:
  - Dispatches 4 parallel requests via `Promise.allSettled` (`/volunteers/me`, `/gamification/summary`, `/registrations/me`, `/events`), **but** uses a single shared `isLoading` state (blocking the entire dashboard until the slowest endpoint resolves) and silently ignores failures in `profile`, `summary`, and `registrations`.
  - `web/src/lib/api-client.ts` polls `/unread-count` with a 15s timeout/interval and has no in-flight GET deduplication across components.
- **Flutter Mobile (`mobile/lib/`)**:
  - `mobile/lib/core/network/api_client.dart` and Riverpod providers need inspection for in-flight request deduplication, `autoDispose` vs `keepAlive` cache retention, and selective `ref.select` rebuild scoping.

---

## 3. Top Priority Bottlenecks Targeted in P1.1–P1.7

1. **`GET /api/v1/gamification/achievements/me` (36 SQL queries per GET)**: Biggest single backend bottleneck — evaluates and queries metrics per badge on every read.
2. **`GET /api/v1/events/{id}/attendance` (11 queries) & `GET /api/v1/registrations/me` (10 queries)**: Excessive relationship / round-trip queries.
3. **Missing Partial & Composite Indexes**: Unread notifications (`WHERE is_read = false`), `point_transactions` `(volunteer_profile_id, cycle_year, created_at DESC)`, `event_registrations` `(event_id, status)`.
4. **Shared Cache Disabled (`ENABLE_IN_MEMORY_CACHE=False`)**: Public/year-scoped read endpoints (`events`, `leaderboard`, `achievement_definitions`) hit PostgreSQL on every request even for identical parameters.
5. **Frontend Coupling**: Single `isLoading` gate on Volunteer Dashboard and duplicated GETs on navigation.
