# Maatram Digital Badge System — Test Evidence

**Date**: 2026-12-21  
**Branch**: `main` (Base commit audited: `b990245`, hardened & re-verified)  

---

## 1. Backend Regression & Edge-Case Suite (`pytest`)
**Command**:
```powershell
cd server ; ..\.venv\Scripts\python.exe -m pytest tests/test_digital_badges.py tests/test_gamification.py tests/test_event_completion.py tests/test_attendance.py tests/test_applications.py tests/test_registrations.py tests/test_database_models.py tests/test_notifications.py -q
```
**Observed Output**:
```text
......................................................................   [100%]
70 passed, 717 warnings in 92.12s (0:01:32)
```

### Coverage Highlights in `tests/test_digital_badges.py`
1. `test_all_19_official_badges_seeded_with_exact_metadata` — verifies all 19 definitions (`BDG-01`..`BDG-19`), unique codes, artwork PNG mappings, tiers, and scopes.
2. `test_first_spark_unlocks_only_when_approved` — verifies pending users remain locked; approved users unlock `BDG-01`.
3. `test_hours_points_diversity_mentor_corporate_campus_and_streaks` — verifies multi-strategy unlocking and confirms non-consecutive months do NOT unlock 6-month streak.
4. `test_early_bird_unlocks_for_registrations_within_24h` — verifies `BDG-17` 24-hour signup rule.
5. `test_period_leaderboard_badges_and_no_duplicates` — verifies `BDG-10` (Quarter Top 10) & `BDG-11` (Month #1) and idempotent re-evaluation.
6. `test_api_year_filtering_security_and_admin_revocation` — verifies lifetime awards persist across `cycle_year` filters, `403` RBAC enforcement, and audited award revocation.
7. `test_hours_exact_boundaries_and_compensation_reversal` — verifies `4.99` vs `5.00`, `9.99` vs `10.00`, `24.99` vs `25.00`, `49.99` vs `50.00`, and `99.99` vs `100.00` boundaries.
8. `test_onboarding_application_required_and_notification_created_once` — verifies `VolunteerApplication.status == 'APPROVED'` requirement and single `ACHIEVEMENT_UNLOCKED` notification.
9. `test_streak_timezone_ist_and_early_bird_publication_audit` — verifies `Asia/Kolkata` month boundary (`2026-01-31 19:00 UTC` = Feb IST) and `AuditLog` publication timestamp for `Early Bird`.
10. `test_api_security_and_deactivation_preserves_existing_awards` — verifies `401` unauthenticated, `403` volunteer RBAC, and preservation of earned awards when a badge is deactivated.

---

## 2. Backend Static Analysis (`ruff`)
**Command**:
```powershell
..\.venv\Scripts\python.exe -m ruff check src/services/achievement_engine.py tests/test_digital_badges.py
```
**Observed Output**:
```text
All checks passed!
```

---

## 3. Flutter Widget, Responsive Viewport & Static Analysis
**Command**:
```powershell
cd mobile ; flutter test test/digital_badges_test.dart ; flutter analyze lib/features/gamification lib/features/more/presentation/profile_screen.dart lib/core/models/achievement_model.dart
```
**Observed Output**:
```text
00:03 +7: All tests passed!
Analyzing 3 items...
No issues found! (ran in 15.9s)
```
Verified viewports (`0` overflow errors): `320dp`, `360dp`, `390dp`, `430dp`, `768dp`, plus badge details modal and error/retry state.

---

## 4. Live PostgreSQL Verification (Read-Only)
- `alembic_version`: `f1a2b3c4d5e6`
- `achievement_definitions`: 19 active official badges (`BDG-01`..`BDG-19`) + 4 legacy inactive codes.
- `volunteer_achievements`: 2 earned records present.
