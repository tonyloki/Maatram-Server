# Maatram Digital Badge System — Test Evidence

**Date**: 2026-12-21  
**Branch**: `main` (Base commit audited: `b990245`, hardened & re-verified)  

---

## 1. Full Backend Regression & Edge-Case Suite (`pytest`)
**Command**:
```powershell
cd server ; ..\.venv\Scripts\python.exe -m pytest tests/ --ignore=tests/test_integrated_live.py --ignore=tests/verify_supabase_schema.py --ignore=tests/test_concurrency.py --ignore=tests/test_concurrency_group5.py --ignore=tests/test_isolated_migrations.py -q
```
**Observed Output (prior to OpenAPI export)**:
```text
2 failed, 237 passed, 2167 warnings in 160.31s (0:02:40)
```
1. `tests/contract/test_openapi_drift.py::test_openapi_structural_drift`: Fixed by running `python -m src.scripts.export_openapi` (`openapi.json` updated) — subsequently **PASSED**.
2. `tests/test_sprint1_acceptance.py::test_volunteer_application_journeys`: **FAILED (Pre-existing)** — expects `403` on pending volunteer login, whereas commit `841e19e` intentionally enabled pending volunteer login (`200`) for the Application Status Page (unrelated to the badge system).

**Badge-Specific Suite (`tests/test_digital_badges.py`)**:
```text
11 passed, 51 warnings in 5.92s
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

## 3. Flutter Widget, Responsive Viewport, Analyzer & Build
**Badge Widget & Responsive Tests**:
```powershell
cd mobile ; flutter test test/digital_badges_test.dart
```
**Observed Output**: `00:03 +7: All tests passed!` (320dp, 360dp, 390dp, 430dp, 768dp viewports, badge details modal, error/retry state).

**Targeted Flutter Analyzer (Badge & Profile Files)**:
```powershell
cd mobile ; flutter analyze lib/features/gamification lib/features/more/presentation/profile_screen.dart lib/core/models/achievement_model.dart
```
**Observed Output**: `No issues found! (ran in 15.9s)`

**Full Repo `flutter analyze` & `flutter build web --no-pub`**:
- **FAILED (Pre-existing unrelated defect)**: `lib/features/registration/presentation/steps/step5_privacy_consent.dart` has a pre-existing broken working-tree edit (syntax/const errors) that blocks full `flutter build web`. No errors exist in any badge or profile files.

---

## 4. Live PostgreSQL Verification (Read-Only)
- `alembic_version`: `f1a2b3c4d5e6`
- `achievement_definitions`: 19 active official badges (`BDG-01`..`BDG-19`) + 4 legacy inactive codes.
- `volunteer_achievements`: 2 earned records present.
