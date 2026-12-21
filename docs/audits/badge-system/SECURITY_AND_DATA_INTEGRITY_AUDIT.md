# Maatram Digital Badge System — Security & Data Integrity Audit

---

## 1. Authentication, Authorization & RBAC
- **Volunteer Endpoints** ([gamification.py](file:///c:/Users/Logesh/Documents/Maatram_Gamification/server/src/api/v1/gamification.py)):
  - `GET /api/v1/achievements`, `GET /api/v1/gamification/achievements/me`, `GET /api/v1/gamification/achievements/{badge_id}` all depend on `get_current_user`.
  - Identity is resolved exclusively from `current_user.id` -> `VolunteerProfile.user_id`. No `volunteer_id` query/path parameter is accepted on volunteer routes, preventing IDOR.
- **Admin Endpoints** ([admin.py](file:///c:/Users/Logesh/Documents/Maatram_Gamification/server/src/api/v1/admin.py)):
  - `GET /api/v1/admin/achievements`
  - `PATCH /api/v1/admin/achievements/{badge_id}` (`verify_csrf` + `require_role("ADMIN", "SUPER_ADMIN")`)
  - `GET /api/v1/admin/achievements/{badge_id}/awards` (`require_role("ADMIN", "SUPER_ADMIN")`)
  - `POST /api/v1/admin/achievements/awards/{award_id}/revoke` (`verify_csrf` + `require_role("ADMIN", "SUPER_ADMIN")`)
  - `POST /api/v1/admin/achievements/evaluate-period` (`verify_csrf` + `require_role("ADMIN", "SUPER_ADMIN")`)
  - Verified via tests: unauthenticated requests return `401`, volunteer tokens on any admin badge route return `403`.

---

## 2. Database Integrity & Concurrency Safety
- **Migration**: `f1a2b3c4d5e6_digital_badge_achievement_system.py` applied to live Supabase PostgreSQL (`alembic_version = f1a2b3c4d5e6`).
- **Constraints Verified**:
  - `chk_events_category`: includes `CAREER_GUIDANCE`.
  - `chk_achievements_tier`: `STARTER | BRONZE | SILVER | GOLD | PLATINUM`.
  - `chk_achievements_scope`: `LIFETIME | CALENDAR_YEAR | MONTH | QUARTER | ROLLING_PERIOD`.
  - `chk_volunteer_achievements_status`: `EARNED | REVOKED`.
  - `uq_volunteer_achievement_period`: `(volunteer_profile_id, achievement_id, evaluation_period)` prevents duplicate awards at the database level.
- **Concurrency Handling**: `achievement_engine.py` wraps every `VolunteerAchievement` insert in `async with db.begin_nested():` and catches `IntegrityError` so concurrent workers never crash or duplicate notifications.

---

## 3. Auditability & Artwork Separation
- **Audit Logs**: Definition toggles (`ACHIEVEMENT_DEFINITION_UPDATED`), period evaluations (`ACHIEVEMENT_PERIOD_EVALUATED`), and award revocations (`VOLUNTEER_ACHIEVEMENT_REVOKED`) all write immutable `AuditLog` entries with `actor_user_id`, `old_state`, `new_state`, and `reason`.
- **Artwork vs Logic Separation**:
  - Original 3D PNGs in `mobile/assets/badges/` serve strictly as the visual layer.
  - All eligibility, progress, unlocking, timestamps, evidence, and revocations reside in PostgreSQL and `achievement_engine.py`.
