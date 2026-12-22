# MAATRAM — DEEP END-TO-END BADGE SYSTEM QA & SCREENSHOT EVIDENCE REPORT

**Date:** 2026-12-22 (IST / Asia/Kolkata)  
**Target:** Maatram Volunteering & Gamification Portal (FastAPI Backend + PostgreSQL 18 + Flutter Web Mobile App)  
**Verdict:** **PASS WITH MINOR UI OBSERVATIONS**

---

## 1. Executive Summary

A full, real-application end-to-end QA pass was executed against an **isolated PostgreSQL 18 database** (`127.0.0.1:5433/maatram_qa`), a **live FastAPI backend** (`http://127.0.0.1:8000/api/v1`), and the **compiled Flutter Web application** (`http://127.0.0.1:8085` at `390x844` mobile viewport).

The primary end-to-end workflow — **Volunteer Login → Event Registration → Admin Selection & Check-in → Check-out (`300` mins / `5.00` hrs) → Atomic Event Completion (`complete-and-award`) → Point Transaction (`20.00` pts) → Achievement Evaluation (`BDG-02 Icebreaker`, `BDG-03 Verified Changemaker`) → Notification Persistence → Deep-Link Navigation (`View Badge`, no 404) → Automatic Me/Profile Synchronization (`1/19` → `3/19` without logout or restart) → Year Filter (`2026` ↔ `2025`) → Independent Volunteer Account Verification (`1/19`)** — **PASSED** with genuine database records, API responses, and 15 captured screenshots (`SS-01` through `SS-15`).

Two minor secondary UI observations were uncovered during live browser QA and are documented honestly in Section 8 (neither blocks badge awarding, notification deep-linking, or profile synchronization).

---

## 2. Test Environment & Isolation

| Component | Configuration |
|---|---|
| **PostgreSQL** | Isolated PostgreSQL 18 instance on `127.0.0.1:5433`, database `maatram_qa` (Alembic `head`: `a1b2c3d4e5f6`). Production Supabase was **never** touched. |
| **FastAPI Backend** | `uvicorn src.main:app --host 127.0.0.1 --port 8000` (`ENVIRONMENT=development`) connected exclusively to `maatram_qa`. |
| **Flutter Web App** | `flutter build web --no-pub` served at `http://127.0.0.1:8085`, tested via Chrome DevTools at `390x844` mobile portrait viewport. |
| **Timezone** | `Asia/Kolkata` (`IST`, UTC+05:30). |
| **Test Accounts** | Admin: `qa_admin@example.com` (`5bc497a8-47dc-455b-b079-040f39bf346d`)<br>Volunteer 1 (`Aarav Sharma`): `qa_vol1@example.com` (User `f43c23a8-6d76-4eec-8117-05fd36fb96d5`, Profile `81a09bf7-aa59-4780-9e70-2f520b0c33f3`)<br>Volunteer 2 (`Diya Nair`): `qa_vol2@example.com` (User `d4177986-fe2e-4574-86ff-49315744878c`, Profile `e3d83cd5-fcc6-4a8f-a964-cff9163f3b1a`) |
| **Test Event** | `QA School Mentoring Drive` (`27199bd0-0d4e-4f3e-9c5d-b30442765047`, category `SCHOOL_VISIT`, mode `OFFLINE`) |

---

## 3. Fixes Applied During QA Preparation

To make live browser QA and automatic profile synchronization work cleanly without logout/restart:

1. **Automatic Profile Achievement Synchronization** ([gamification_repository.dart](file:///c:/Users/Logesh/Documents/Maatram_Gamification/mobile/lib/features/gamification/data/gamification_repository.dart), [achievements_tab_view.dart](file:///c:/Users/Logesh/Documents/Maatram_Gamification/mobile/lib/features/gamification/presentation/widgets/achievements_tab_view.dart), [achievement_detail_screen.dart](file:///c:/Users/Logesh/Documents/Maatram_Gamification/mobile/lib/features/gamification/presentation/achievement_detail_screen.dart)):
   - Added `achievementsRefreshProvider` (`StateProvider<int>`).
   - Updated `AchievementsTabView` with `WidgetsBindingObserver` (`didChangeAppLifecycleState(AppLifecycleState.resumed)`) and `ref.listen<int>(achievementsRefreshProvider, ...)` so mounted Profile/Achievements tabs refresh automatically when returning from notifications/badge details or resuming the app.
   - Incremented `achievementsRefreshProvider` in `AchievementDetailScreen` when an earned badge detail loads.
2. **Flutter Web Semantics Activation** ([main.dart](file:///c:/Users/Logesh/Documents/Maatram_Gamification/mobile/lib/main.dart)):
   - Enabled `SemanticsBinding.instance.ensureSemantics()` when `kIsWeb` is true so browser accessibility/UI automation can inspect and interact with Flutter Web widgets reliably.

---

## 4. Real Database & API Evidence (Primary E2E Flow)

Recorded in [qa_db_and_api_evidence.json](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/test-results/qa_db_and_api_evidence.json):

- **Registration (`event_registrations`)**: `671f6f86-9e2d-403f-b8f2-8bd6eae34134` — transitioned `SUBSCRIBED` → `SELECTED` (`selected_at: 2026-12-22 14:31:13.326754+00:00`).
- **Attendance (`attendance_records`)**: `b36a67f2-6b8c-4414-bf27-97cd8c0ca210` — checked in `09:31:13Z`, checked out `14:32:10Z`, `duration_minutes: 300` (`5.00` hours), `status: COMPLETED`.
- **Event Completion (`POST /api/v1/gamification/events/{event_id}/complete-and-award`)**:
  - `status`: `COMPLETED`
  - `total_volunteers_awarded`: `1`
  - `total_points_awarded`: `"20.00"` (`10.00` event points + `10.00` hour points)
  - `total_hours_credited`: `"5.00"`
  - `achievements_awarded_count`: `2`
- **Point Transaction (`point_transactions`)**: `856609de-7a9e-4882-b539-9951959342d3`, `transaction_type: EVENT_COMPLETION`, `cycle_year: 2026`, `total_points: 20.00`, `hours_credited: 5.00`.
- **Volunteer Achievements (`volunteer_achievements`)**:
  1. `BDG-01` **First Spark** (`STARTER`, `LIFETIME`): `28ea5dcc-5829-48b9-b8b7-e8db3aa98deb`, `achievement_value: 1.00`, `status: EARNED`.
  2. `BDG-02` **Icebreaker** (`STARTER`, `LIFETIME`): `e431295c-7ad9-4656-8850-a58800f1ad36`, `achievement_value: 1.00`, `status: EARNED`, `evidence: {"trigger_source": "EVENT_COMPLETION", "verified_events_count": 1}`.
  3. `BDG-03` **Verified Changemaker** (`BRONZE`, `LIFETIME`): `9ce6ef03-d0ec-402a-887c-c1cad64ff322`, `achievement_value: 5.00`, `status: EARNED`, `evidence: {"trigger_source": "EVENT_COMPLETION", "verified_hours": "5.00"}`.
- **Duplicate Award Check**: `0` duplicate rows in `volunteer_achievements` (`GROUP BY volunteer_profile_id, achievement_id, evaluation_period HAVING COUNT(*) > 1`).
- **Notifications (`notifications`)**:
  - `64578c67-9204-42a6-a177-97854ae46107`: `Badge Unlocked: First Spark` → `/achievements/290b4b42-2350-407d-ba46-dec1aea3244e`
  - `08246ad1-85a1-4937-aee9-cbc92e4ac5c6`: `Badge Unlocked: Icebreaker` → `/achievements/260af2f4-b1dc-4a89-bb37-af347305b206` (`is_read: True`, `read_at: 2026-12-22 14:32:57.361246+00:00`)
  - `cf517978-0e8c-449d-9931-6047bfd80f1b`: `Badge Unlocked: Verified Changemaker` → `/achievements/fea36497-dc34-4170-bc74-8b087c1b0466`

---

## 5. Screenshot Evidence Index (`SS-01` – `SS-15`)

All 15 screenshots are preserved unaltered in `artifacts/badge-e2e/screenshots/`:

| ID | Checkpoint | Status | Artifact |
|---|---|---|---|
| **SS-01** | Volunteer dashboard before activity (`qa_vol1@example.com`) | PASS | [SS-01_dashboard_before_activity.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-01_dashboard_before_activity.png) |
| **SS-02** | Event details (`QA School Mentoring Drive`) | PASS | [SS-02_event_details.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-02_event_details.png) |
| **SS-03** | Registration confirmation | PASS | [SS-03_registration_confirmation.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-03_registration_confirmation.png) |
| **SS-04** | Check-in confirmation (`My Activity` `IN_PROGRESS`) | PASS | [SS-04_check_in_confirmation.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-04_check_in_confirmation.png) |
| **SS-05** | Completed volunteering activity (`Completed Activities`) | PASS | [SS-05_completed_volunteering_activity.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-05_completed_volunteering_activity.png) |
| **SS-06** | Check-out / verified attendance detail | PARTIAL (UI shows `—` for hours/points/log) | [SS-06_checkout_verified_attendance.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-06_checkout_verified_attendance.png) |
| **SS-07** | Badge unlock notification (`Badge Unlocked: Icebreaker` + `View Badge`) | PASS | [SS-07_badge_unlock_notification.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-07_badge_unlock_notification.png) |
| **SS-08** | Badge detail opened from notification (`View Badge`, no 404) | PASS | [SS-08_badge_detail_from_notification.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-08_badge_detail_from_notification.png) |
| **SS-09** | Me/Profile before badge unlock (`1 of 19 Badges Unlocked`) | PASS | [SS-09_profile_before_badge_unlock.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-09_profile_before_badge_unlock.png) |
| **SS-10** | Me/Profile after badge unlock (auto-synced without logout/restart) | PASS | [SS-10_profile_after_badge_unlock.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-10_profile_after_badge_unlock.png) |
| **SS-11** | Updated badge counts (`3 of 19 Badges Unlocked`, `3/3`) | PASS | [SS-11_updated_badge_counts.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-11_updated_badge_counts.png) |
| **SS-12** | Badge detail opened directly from Profile | PASS | [SS-12_badge_detail_from_profile.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-12_badge_detail_from_profile.png) |
| **SS-13** | Year filter `2026` active on Profile/Achievements | PASS | [SS-13_year_filter_2026.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-13_year_filter_2026.png) |
| **SS-14** | Year filter `2025` active (lifetime badges remain visible) | PASS | [SS-14_year_filter_2025.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-14_year_filter_2025.png) |
| **SS-15** | Independent Volunteer 2 (`qa_vol2@example.com`, `1 of 19 Badges Unlocked`) | PASS | [SS-15_independent_volunteer2_profile.png](file:///c:/Users/Logesh/Documents/Maatram_Gamification/artifacts/badge-e2e/screenshots/SS-15_independent_volunteer2_profile.png) |

---

## 6. 19-Badge Verification Matrix (Honest Classification)

| Code | Badge Name | Scope | Verification Level | Evidence |
|---|---|---|---|---|
| **BDG-01** | First Spark | LIFETIME | **Full Application E2E Tested** | Live Flutter Web (`SS-09`, `SS-15`) + PostgreSQL `28ea5dcc...` |
| **BDG-02** | Icebreaker | LIFETIME | **Full Application E2E Tested** | Live Flutter Web (`SS-07`, `SS-08`, `SS-10`, `SS-12`) + PostgreSQL `e431295c...` |
| **BDG-03** | Verified Changemaker | LIFETIME | **Full Application E2E Tested** | Live Flutter Web (`SS-10`, `SS-11`) + PostgreSQL `9ce6ef03...` |
| **BDG-04** | Helping Hand | LIFETIME | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` (42/42 backend pass) |
| **BDG-05** | Heart of Gold | LIFETIME | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-06** | Dedicated Pillar | LIFETIME | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-07** | Century Servant | LIFETIME | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-08** | Point Collector | LIFETIME | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-09** | Momentum Maker | LIFETIME | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-10** | Top 10 Trailblazer | QUARTER | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_badge_scheduler.py` |
| **BDG-11** | Impact Champion | MONTH | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_badge_scheduler.py` |
| **BDG-12** | Steady Stepper | ROLLING_PERIOD | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-13** | Unstoppable | ROLLING_PERIOD | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-14** | Evergreen Volunteer | ROLLING_PERIOD | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-15** | Mentor's Touch | LIFETIME | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-16** | Event Dynamo | LIFETIME | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-17** | Early Bird | LIFETIME | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-18** | Campus Connector | LIFETIME | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |
| **BDG-19** | Corporate Catalyst | LIFETIME | **API / Integration Tested** | `tests/test_badge_e2e_triggers.py` & `tests/test_digital_badges.py` |

---

## 7. Automated Regression Suites Executed

1. **Backend Badge, E2E Trigger, Year Filter, Scheduler & Notification Suite**:
   - Command: `cd server; ..\.venv\Scripts\python.exe -m pytest tests/test_year_filter_and_notification_e2e.py tests/test_badge_e2e_triggers.py tests/test_digital_badges.py tests/test_badge_scheduler.py tests/test_provider_verification.py tests/test_notifications.py -q`
   - Result: **`42 passed`** in `92.91s` (0 failures, 0 skipped).
2. **Flutter Digital Badges & Deep-Link Widget/Router Suite**:
   - Command: `cd mobile; flutter test test/digital_badges_test.dart`
   - Result: **`9 passed`** (0 failures, including 320/360/390/430/768 dp overflow checks, error/retry state, `/achievements/:id` deep link, invalid badge ID handling, and `View Badge` navigation).

---

## 8. Observed Minor UI Issues (Documented Without Masking)

1. **Activity Details Attendance/Points Placeholders (`SS-06`)**: Opening `Activity Details` for a completed event displays `Completed` status correctly, while `Event Attendance`, `Hours Credited`, `Points Earned`, and `Attendance Log Check-in / Check-out` render `—` instead of `5.00 hrs` / `20.00 pts` / timestamps.
2. **Stale Profile Header Name on In-Session Account Switch (`SS-15`)**: Logging out of `qa_vol1@example.com` and logging in as `qa_vol2@example.com` without reloading the browser tab updated the email (`qa_vol2@example.com`) and the `Achievements` tab (`1 of 19 Badges Unlocked`), while the Home/More/Profile Overview header continued displaying `Aarav S.` / `Aarav Sharma` until a full refresh.

---

## 9. Cleanup Confirmation

- All temporary QA background daemons (PostgreSQL 18 on `5433`, FastAPI on `8000`, static Flutter Web server on `8085`) were terminated.
- Temporary PostgreSQL data directory `pgdata-qa-5433` was deleted.
- Production Supabase, git remotes, and live notification channels were not modified.
