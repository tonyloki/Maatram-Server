# Maatram — Critical Badge System & Year Filter Integration Repair Report

**Date**: 2026-12-22  
**Scope**: End-to-end repair of Badge Awarding/Display, Notification "View Badge" 404, Static Volunteer Me Section, and Per-User Global Year Filter across FastAPI (`server/`), Next.js (`web/`), and Flutter (`mobile/`).  
**Change Control**: All changes remain uncommitted locally; no production migrations, live Supabase writes, or real email/push campaigns were executed.

---

## 1. Root Cause of Every Reported Issue

1. **Volunteer Me Section Displayed Static Mock Badges (`web/src/app/volunteer/profile/page.tsx`)**:
   - Line 107 called `apiClient("/achievements")` (404 — the real endpoint is `/gamification/achievements/me`) and discarded the result into `const [_achievements, setAchievements]`.
   - Tab 4 (`Achievements`) and the `My Achievements` bottom card rendered **hardcoded 4-badge SVG mock data** (`"3 of 4 Badges Unlocked"`, `badge-first-step.svg`, `badge-mentor-star.svg`, `badge-century-club.svg`, `badge-super-volunteer.svg`, `"Earned on 7 Nov 2026"`).
2. **Clicking "View Badge" from a Notification Navigated to a 404 Page (`web/` + `mobile/`)**:
   - `achievement_engine._notify_badge_unlocked()` emits `action_url = "/achievements/{badge_id}"`.
   - **Next.js (`web/`)**: `web/src/app/volunteer/notifications/page.tsx` linked directly to `n.action_url` (`/achievements/{id}`), which **did not exist** in `web/src/app/`, causing a Next.js 404 page.
   - **Flutter (`mobile/`)**: `NotificationDetailsScreen` hardcoded `"View Related Event"` for all notification types and had no `initState` fetch when opened via deep link `/notifications/:id` without an in-memory `extra` object.
3. **Global Year Filter Was Not Implemented Correctly (`server/`, `web/`, `mobile/`)**:
   - `User` lacked a persisted per-user `preferred_cycle_year` preference.
   - `GET /api/v1/events`, `GET /api/v1/registrations/me`, and `GET /api/v1/admin/dashboard` ignored `cycle_year`.
   - `web/` and `mobile/` had no shared per-user global year filter provider or header selector; pages either omitted `cycle_year` or used disconnected local component state.

---

## 2. Files Inspected

- **Backend**: `server/src/models/users.py`, `server/src/schemas/user.py`, `server/src/services/user_service.py`, `server/src/api/v1/users.py`, `server/src/api/v1/events.py`, `server/src/services/event_service.py`, `server/src/repositories/event_repo.py`, `server/src/api/v1/registrations.py`, `server/src/services/registration_service.py`, `server/src/repositories/registration_repo.py`, `server/src/api/v1/notifications.py`, `server/src/schemas/notification.py`, `server/src/api/v1/admin.py`, `server/src/services/report_service.py`, `server/src/repositories/report_repo.py`.
- **Web (`web/`)**: `web/src/app/layout.tsx`, `web/src/types/index.ts`, `web/src/lib/auth-context.tsx`, `web/src/components/navigation/volunteer-shell.tsx`, `web/src/components/navigation/admin-shell.tsx`, `web/src/app/volunteer/profile/page.tsx`, `web/src/app/volunteer/notifications/page.tsx`, `web/src/app/volunteer/dashboard/page.tsx`, `web/src/app/volunteer/events/page.tsx`, `web/src/app/volunteer/activity/page.tsx`, `web/src/app/volunteer/leaderboard/page.tsx`, `web/src/app/admin/dashboard/page.tsx`, `web/src/app/admin/events/page.tsx`, `web/src/app/admin/leaderboard/page.tsx`.
- **Mobile (`mobile/`)**: `mobile/pubspec.yaml`, `mobile/lib/features/more/presentation/notification_details_screen.dart`, `mobile/lib/features/more/presentation/profile_screen.dart`, `mobile/lib/features/more/presentation/more_screen.dart`, `mobile/lib/features/home/state/home_controller.dart`, `mobile/lib/features/home/data/home_repository.dart`, `mobile/lib/features/home/presentation/widgets/home_header.dart`, `mobile/lib/features/gamification/presentation/widgets/achievements_tab_view.dart`.

---

## 3. Files Modified & Created

- **Backend (`server/`)**:
  - `server/src/models/users.py`, `server/alembic/versions/a1b2c3d4e5f6_add_user_preferred_cycle_year.py`
  - `server/src/schemas/user.py`, `server/src/services/user_service.py`, `server/src/api/v1/users.py`
  - `server/src/api/v1/events.py`, `server/src/services/event_service.py`
  - `server/src/api/v1/registrations.py`, `server/src/services/registration_service.py`, `server/src/repositories/registration_repo.py`
  - `server/src/api/v1/notifications.py`
  - `server/src/api/v1/admin.py`, `server/src/services/report_service.py`, `server/src/repositories/report_repo.py`
  - `server/openapi.json`
  - `server/tests/test_year_filter_and_notification_e2e.py` (new)
- **Web (`web/`)**:
  - `web/src/app/achievements/[id]/page.tsx` (new — fixes Notification "View Badge" 404)
  - `web/src/lib/year-filter-context.tsx` (new)
  - `web/src/components/navigation/global-year-select.tsx` (new)
  - `web/src/types/index.ts`, `web/src/lib/auth-context.tsx`, `web/src/app/layout.tsx`
  - `web/src/components/navigation/volunteer-shell.tsx`, `web/src/components/navigation/admin-shell.tsx`
  - `web/src/app/volunteer/notifications/page.tsx`, `web/src/app/volunteer/profile/page.tsx`
  - `web/src/app/volunteer/dashboard/page.tsx`, `web/src/app/volunteer/events/page.tsx`, `web/src/app/volunteer/activity/page.tsx`, `web/src/app/volunteer/leaderboard/page.tsx`
  - `web/src/app/admin/dashboard/page.tsx`, `web/src/app/admin/events/page.tsx`, `web/src/app/admin/leaderboard/page.tsx`
- **Mobile (`mobile/`)**:
  - `mobile/lib/core/state/year_filter_provider.dart` (new)
  - `mobile/lib/features/more/presentation/notification_details_screen.dart`
  - `mobile/lib/features/gamification/presentation/widgets/achievements_tab_view.dart`
  - `mobile/lib/features/home/data/home_repository.dart`, `mobile/lib/features/home/state/home_controller.dart`, `mobile/lib/features/home/presentation/widgets/home_header.dart`
  - `mobile/test/digital_badges_test.dart`

---

## 4. Backend API Changes

- `PATCH /api/v1/users/me/year-filter`: Persists `preferred_cycle_year` (`2020..2100` or `null`) per authenticated user (`CSRF`-protected), exposed on `GET /api/v1/users/me`.
- `GET /api/v1/notifications/{notification_id}`: Fetches a single notification owned by `current_user.id` for deep-link resolution.
- `GET /api/v1/events`, `GET /api/v1/registrations/me`, `GET /api/v1/admin/dashboard`: Added `cycle_year` query parameter applying `Asia/Kolkata` Jan 1 `00:00:00 IST` to Dec 31 `23:59:59 IST` UTC boundaries in SQL queries.

---

## 5. Flutter Navigation & Me Section Changes

- `NotificationDetailsScreen` now fetches `/notifications/{id}` when opened via deep link without `extra`, labels `ACHIEVEMENT_UNLOCKED` / `/achievements/*` actions as **`View Badge`**, and navigates to `/achievements/:id` (`AchievementDetailScreen`).
- `AchievementsTabView` watches `yearFilterProvider` and reloads `/gamification/achievements/me?cycle_year=...` while preserving `LIFETIME` earned badges.
- **Web Me Section (`web/src/app/volunteer/profile/page.tsx`)**: Removed all 4 static SVG badges, wired `/gamification/achievements/me?cycle_year=...`, and now renders all 19 dynamic badges grouped by category with original 3D PNGs (`/assets/badges/*.png`), tier counts, earned dates, progress bars, loading/error states, and links to `/achievements/{id}`.

---

## 6. Year Filter Implementation Details

- **Per-User Isolation**: `User.preferred_cycle_year` on backend + `YearFilterProvider` (`web/`) and `yearFilterProvider` (`mobile/`) keyed by authenticated user ID. Changing an admin's or volunteer's year never affects any other user.
- **Calendar Boundaries**: `Asia/Kolkata` (`UTC+5:30`) Jan 1 `00:00:00 IST` (`Dec 31 18:30:00 UTC` prior year) through Jan 1 `00:00:00 IST` next year.
- **Lifetime Preservation**: `LIFETIME` badges earned in prior years remain `is_earned: true` when switching to subsequent years.

---

## 7. Database & Migration Changes

- Added Alembic migration `server/alembic/versions/a1b2c3d4e5f6_add_user_preferred_cycle_year.py` (`down_revision = "f1a2b3c4d5e6"`) adding `users.preferred_cycle_year` (`INTEGER`, nullable). Not yet applied to production Supabase.

---

## 8. Tests Executed & Actual Results

| Check | Command | Actual Result |
| :--- | :--- | :--- |
| Backend E2E, Year Filter, Badge, Scheduler, Provider & Notification Tests | `cd server; ..\.venv\Scripts\python.exe -m pytest tests/test_year_filter_and_notification_e2e.py tests/test_badge_e2e_triggers.py tests/test_digital_badges.py tests/test_badge_scheduler.py tests/test_provider_verification.py tests/test_notifications.py -q` | **42 passed** (81.31s) |
| Ruff (All Modified Python Files) | `cd server; ..\.venv\Scripts\python.exe -m ruff check ...` | **All checks passed** |
| Flutter Badge, Deep-Link & View Badge Tests | `cd mobile; flutter test test/digital_badges_test.dart` | **9 passed** |
| Flutter Analyzer (Modified Dart Files) | `cd mobile; flutter analyze --no-pub ...` | **No issues found** |
| Flutter Web Production Build | `cd mobile; flutter build web --no-pub` | **PASS** (`Built build\web`, 239.6s) |
| Next.js TypeScript Check | `cd web; npm run typecheck` | **PASS** (0 errors) |
| Next.js ESLint | `cd web; npm run lint` | **PASS** (0 errors, 42 warnings) |
| Next.js Production Build | `cd web; npm run build` | **PASS** (47/47 routes compiled including `/achievements/[id]` & `/admin/achievements`; Next.js `16.4.4` security upgrade advisory noted) |

---

## 9. Remaining Limitations

1. **Native OS Push Tap (`firebase_messaging`)**: `mobile/pubspec.yaml` does not include `firebase_messaging`; GoRouter deep-link routes (`/achievements/:id`, `/notifications/:id`) are verified in widget/router tests, while native Android/iOS OS push tap from terminated/background state requires `firebase_messaging` + device testing.
2. **Migration `a1b2c3d4e5f6`**: Must be applied (`alembic upgrade head`) to staging/production PostgreSQL before deploying the updated backend.
3. **Next.js `16.4.4` Advisory**: `next build` flagged a known security vulnerability in `16.4.4` and recommended `next upgrade`.

---

## 10. Manual Testing Instructions

1. Apply migration `a1b2c3d4e5f6` on a staging/local PostgreSQL instance (`cd server && alembic upgrade head`), start FastAPI (`uvicorn src.main:app`), and start `web/` (`npm run dev`).
2. **Badge & Notification Flow**: Approve a test volunteer -> complete an event -> verify `BDG-01`/`BDG-02` appear in `/volunteer/profile` (Achievements tab & My Achievements card) -> open `/volunteer/notifications` -> click **View Badge** -> confirm `/achievements/<id>` loads without 404.
3. **Per-User Year Filter**: Log in as Volunteer A (select `2025` in the header) and Volunteer B / Admin in another browser (select `2026`); refresh both and confirm each user retains their own year and lifetime badges remain unlocked.
