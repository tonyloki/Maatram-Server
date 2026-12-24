# MAATRAM — P1.7 LOAD TEST REPORT

**Branch:** `fix/priority-0-correctness-repair`
**Target Environment:** Isolated local PostgreSQL 18 (`127.0.0.1:5433/maatram_p1_bench`, `pool_size=10, max_overflow=5`) seeded with 120 volunteers, 25 events, 450 registrations, 450 attendance records, 450 point transactions, 19 badge definitions, and 50 notifications (`scratch/p1_load_test.py`). Supabase was never used.

---

## 1. Progressive Concurrency Results

Mixed workload across `/api/v1/events`, `/api/v1/gamification/summary/me`, `/api/v1/gamification/achievements/me`, `/api/v1/gamification/leaderboard`, and `/api/v1/notifications/unread-count`:

| Concurrency | Requests | Throughput (RPS) | p50 (ms) | p95 (ms) | p99 (ms) | Error Rate |
|---:|---:|---:|---:|---:|---:|---:|
| 10 | 10 | 19.1 | 407.34 | 518.20 | 518.20 | 0.0% |
| 25 | 25 | 57.8 | 322.24 | 407.18 | 411.58 | 0.0% |
| 50 | 50 | 70.1 | 479.72 | 656.38 | 668.57 | 0.0% |
| 100 | 100 | 76.9 | 930.09 | 1150.50 | 1214.31 | 0.0% |

*Note*: Latency scales smoothly up to 50 concurrent requests (p95 = 656.38 ms) and queues predictably at 100 concurrent requests (p95 = 1150.50 ms) due to the 15-connection pool limit (`pool_size=10, max_overflow=5`).

---

## 2. Burst Registration Concurrency Test

- **Scenario**: 20 simultaneous `POST /api/v1/events/{id}/register` requests by the same volunteer on a published event.
- **Result**: `db_registrations_for_burst_event = 1` (0 duplicate registrations persisted in PostgreSQL, 0 errors).

---

## 3. Observations & Limitations

- Local ASGI + local PostgreSQL 18 eliminates WAN RTT (~20–40 ms per query on Supabase), so remote Supabase latency will scale proportionally with SQL query count; the P1.3 reduction from 36 -> 16 queries on `GET /achievements/me` therefore provides an even larger absolute benefit over WAN.
