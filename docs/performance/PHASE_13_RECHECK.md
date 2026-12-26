# Phase 13 integration recheck

## Rollout

1. Back up the target database and review revisions `d4e5f6a7b8c9`, `e5f6a7b8c9d0` and `f6a7b8c9d0e1` after `c3d4e5f6a7b8`. Run `alembic upgrade head` from the server directory against the intended deployment database before starting the updated API. The migrations add availability, student skills, photo consent links, a consent review flag, a pending media deletion timestamp and the event completion recap and image reference. Older clients may omit the new registration fields.
2. Coordinate the API and web deployment because event completion requires a recap and a registered image. Verify the published OpenAPI contract, event filters, profile fields and dashboard against the migrated database. A schema downgrade drops the new data.
3. Historical gallery bindings default to hidden. An authorized reviewer can inventory pending records with the read-only query below. Check each asset against verified records. Submit its `media_asset_id` and the complete `tagged_volunteer_ids` array to `POST /api/v1/events/{event_id}/photos` using an administrator account. Supply volunteer profile IDs. An explicit empty array confirms that no volunteers appear. Leave uncertain records unreviewed. Each successful review writes an audit entry. Earlier tags cannot be removed by resubmission. Absent or withdrawn consent hides tagged photos. Previous external links may remain accessible.
4. Interrupted media deletions become eligible for recovery after five minutes. Periodic maintenance checks every five minutes. An explicit provider failure during a user request returns HTTP 502 and leaves the record available for another attempt. Monitor repeated recovery failures. Outbox delivery remains at least once.

```sql
SELECT id, event_id, media_asset_id, created_at
FROM event_photos
WHERE consent_reviewed IS FALSE
ORDER BY created_at, id;
```

## Measurements

The event catalogue benchmark uses ten events, 50 simultaneous ASGI requests and both shared and distinct volunteer sessions. Debug mode and the optional response cache were off. Each request checks its own signed token, session ownership, revocation, expiry and current account state. Session reads share a database query only when they arrive in the same event-loop turn. Identical public catalogue reads share work while in progress. The test fixture substitutes the session factory so the application executes its normal database dependency. Earlier SQLite results also included FastAPI dependency override handling.

| Local environment | P95 in milliseconds |
| --- | --- |
| Earlier SQLite measurements, shared session | 248, 251, 281 |
| Earlier PostgreSQL 18 measurements, shared session | 479, 259, 225 |
| SQLite, shared session before final session cleanup | 174.57, 276.64 |
| SQLite, distinct sessions before final session cleanup | 162.88, 177.93 |
| SQLite, final shared session | 240.48 |
| SQLite, final distinct sessions | 175.72 |
| Disposable PostgreSQL 18, distinct sessions, first burst | 243.13 |
| Same PostgreSQL instance, subsequent bursts | 150.13, 153.71, 155.41 |

All listed bursts returned zero HTTP errors. The benchmark still requires P95 below 250 ms and throughput above 15 requests per second. An intermediate SQLite run exceeded the target. The final pass skips empty session commits, relies on the session context manager for closing and reduces HTTP client logging. Local results depend on machine load. They do not establish sustained capacity or remote database latency. On disposable PostgreSQL, migrations upgraded from scratch, downgraded to `c3d4e5f6a7b8` and upgraded again. No deployment database was migrated.

## Verification scope

- The isolated backend run passed 268 tests and skipped three PostgreSQL-only checks. A badge test returned HTTP 401 during a long environment interruption. All 11 badge tests passed on immediate rerun. All 22 tests in the separate PostgreSQL run passed, including the three skipped checks. These suites overlap.
- The personal attendance response includes ledger totals per event, including corrections. Mobile displays no award when the ledger has no entry. The attendance, completion and OpenAPI rerun passed 19 tests.
- All 102 backend source files passed strict mypy. Ruff passed for application source and tests.
- Authentication counters still update synchronously. The periodic worker now removes expired counters. XLSX generation uses a standalone spreadsheet writer in a bounded subprocess.
- Next.js and its ESLint configuration were upgraded together to 16.5.3. The production build passed with TypeScript checks enabled. ESLint reported zero warnings and npm reported zero known production dependency advisories. Admin event selection uses the API categories and India Standard Time. Search cancels superseded requests and supports pagination.
- All 167 Flutter tests outside the screenshot capture suites passed. Dart analysis passed across lib and test, including the capture suites. No screenshots were regenerated.
- The tests do not establish browser or physical-device visual quality, production traffic capacity or delivery by live external services.
