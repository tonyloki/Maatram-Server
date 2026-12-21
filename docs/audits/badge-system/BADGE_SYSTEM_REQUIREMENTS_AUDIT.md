# Maatram Digital Badge & Achievement System — Requirements Audit

**Date**: 2026-12-21  
**Status**: Phase 1 Complete — Conflicts & Missing Source Artifacts Documented for Clarification  

---

## 1. Existing Implementation Inventory

### 1.1 Flutter Mobile Application (`mobile/`)
- **Achievements Screen** ([achievements_screen.dart](file:///c:/Users/Logesh/Documents/Maatram_Gamification/mobile/lib/features/gamification/presentation/achievements_screen.dart)):
  - Fetches `/gamification/achievements/me` via `GamificationRepository.getAchievements()`.
  - Displays a flat 2-column `GridView` with no category grouping, no tier badges, and no progress indicators.
  - Renders generic Material icons (`Icons.military_tech_rounded`, `Icons.lock_outline_rounded`) instead of the mentor's 3D badge artwork.
  - Falls back to 4 hardcoded static badges (`First Step`, `10 Hours`, `Community Hero`, `Centurion`) when the API returns empty/null.
- **Achievement Details Modal** ([achievement_details_modal.dart](file:///c:/Users/Logesh/Documents/Maatram_Gamification/mobile/lib/features/gamification/presentation/achievement_details_modal.dart)):
  - Displays generic icons, title, `Unlocked` / `Locked Milestone` pill, description, and awarded date. Does not display tier, category, target/progress, evaluation scope, or qualifying evidence.
- **Profile Screen** ([profile_screen.dart](file:///c:/Users/Logesh/Documents/Maatram_Gamification/mobile/lib/features/more/presentation/profile_screen.dart)):
  - Does **not** have an Achievements tab; currently only shows avatar, quick stats (`Karma Points`, `Total Hours`, `Leaderboard`), and `Contact & Organization`.
  - Achievements are only reachable via `PointsOverviewScreen` -> `Achievements & Badges`.
- **Data Models** ([achievement_model.dart](file:///c:/Users/Logesh/Documents/Maatram_Gamification/mobile/lib/core/models/achievement_model.dart)):
  - `AchievementModel` only models `id`, `code`, `title`, `description`, `iconUrl`, `category`, `criteriaType`, `criteriaThreshold`, `isActive`, `isEarned`, `awardedAt`. Missing: `tier`, `targetUnit`, `evaluationScope`, `currentValue`, `progressPercent`, `evidenceSummary`, `criteriaConfig`.

### 1.2 Web Application (`web/`)
- The `web/` directory in this workspace (`c:\Users\Logesh\Documents\Maatram_Gamification\web`) is currently **empty** (no source files present in this repository).

---

## 2. Existing Database Structures (`server/src/models/`)

### 2.1 `achievement_definitions` ([gamification.py](file:///c:/Users/Logesh/Documents/Maatram_Gamification/server/src/models/gamification.py#L84-L111))
- Columns: `id` (UUID PK), `code` (VARCHAR(50), UNIQUE), `title` (VARCHAR(100)), `description` (TEXT), `icon_url` (VARCHAR(255)), `category` (VARCHAR(50)), `criteria_type` (VARCHAR(50)), `criteria_threshold` (NUMERIC(8,2)), `is_active` (BOOLEAN), `created_at` (TIMESTAMPTZ).
- Constraint: `criteria_type IN ('TOTAL_HOURS', 'TOTAL_EVENTS', 'CATEGORY_EVENTS', 'STREAK')`.
- **Gaps**: Missing `tier`, `target_unit`, `evaluation_scope`, `criteria_config` (JSONB), `sort_order`, `updated_at`, and expanded `criteria_type` strategies (onboarding, points, leaderboard rank, diversity, early registration, organization volunteering).

### 2.2 `volunteer_achievements` ([gamification.py](file:///c:/Users/Logesh/Documents/Maatram_Gamification/server/src/models/gamification.py#L114-L143))
- Columns: `id` (UUID PK), `volunteer_profile_id` (UUID FK -> `volunteer_profiles.id`), `achievement_id` (UUID FK -> `achievement_definitions.id`), `awarded_at` (TIMESTAMPTZ).
- Constraint: `UniqueConstraint("volunteer_profile_id", "achievement_id", name="uq_volunteer_achievement")`.
- **Gaps**: Missing `achievement_value`, `evaluation_period` (e.g. `2026-Q1`, `LIFETIME`), `evidence_metadata` (JSONB), `status` (`EARNED`, `REVOKED`), and audit/correction columns (`revoked_at`, `revoked_by_user_id`, `revocation_reason`).

### 2.3 Supporting Tables
- `point_transactions`: Immutable append-only ledger (`NUMERIC(8, 2)`), `cycle_year`, `hours_credited`, `total_points`, `transaction_type` (`EVENT_COMPLETION`, `MANUAL_ADJUSTMENT`, `ACHIEVEMENT_BONUS`, `COMPENSATION_REVERSAL`).
- `attendance_records`: Tracks `check_in_time`, `check_out_time`, `duration_minutes`, `status` (`IN_PROGRESS`, `COMPLETED`, `INCOMPLETE`, `ABSENT`).
- `events`: `category IN ('SCHOOL_VISIT', 'BGV', 'ADMISSIONS', 'MOCK_INTERVIEW', 'PANEL_INTERVIEW', 'OTHER')`.
- `volunteer_profiles` + `student_profiles` / `alumni_profiles` / `corporate_profiles`: Stores institution/college/company details and `users.status` / `volunteer_applications.status`.

---

## 3. Existing Badge-Related Backend Code

- **Repository** ([gamification_repo.py](file:///c:/Users/Logesh/Documents/Maatram_Gamification/server/src/repositories/gamification_repo.py#L244-L333)):
  - Seeds only 4 placeholder badges (`FIRST_STEP`, `DEDICATED_VOLUNTEER`, `PILLAR_OF_MAATRAM`, `CENTURION`) with non-existent `https://assets.maatram.org/badges/*.svg` URLs.
- **Service** ([gamification_service.py](file:///c:/Users/Logesh/Documents/Maatram_Gamification/server/src/services/gamification_service.py#L456-L504)):
  - `_evaluate_volunteer_achievements()` is only called during `complete_and_award_event()`.
  - Only evaluates `TOTAL_EVENTS` and `TOTAL_HOURS` (lifetime).
  - `get_my_achievements()` returns definitions + earned timestamp, with no progress calculation and no `cycle_year` parameter.
- **API Router** ([gamification.py](file:///c:/Users/Logesh/Documents/Maatram_Gamification/server/src/api/v1/gamification.py#L291-L309)):
  - Only exposes `GET /achievements` and `GET /gamification/achievements/me`. No individual badge detail endpoint, no progress endpoint, no admin badge management or award correction endpoints.

---

## 4. Mentor's Requirements & Artwork Inventory

### 4.1 Source Documents Located
1. **PDF**: `C:\Users\Logesh\Downloads\Digital Badges Doc.pdf` (10 pages, defines 17 badges numbered 1–17).
2. **ZIP Archive**: `Maatram_Volunteer_Badges_3D_NoBG_NoText_v2.zip` (20 PNG files, 3D artwork with transparent background and no baked text).
3. **Spreadsheet**: **Not found** in the workspace or local user directories.

### 4.2 Artwork Inventory & PDF Reconciliation

| ZIP # | Artwork Filename | Size (bytes) | PDF # & Name | PDF Category | PDF Tier | PDF Criteria & Target |
| :--- | :--- | ---: | :--- | :--- | :--- | :--- |
| 01 | `01_first_spark_starter.png` | 262,210 | #1 First Spark | Getting Started & Onboarding | Starter | Complete 6-step registration & approved by admin (1 Profile) |
| 02 | `02_icebreaker_starter.png` | 271,534 | #2 Icebreaker | Getting Started & Onboarding | Starter | Register & attend very first volunteer event (1 Events) |
| 03 | `03_verified_changemaker_bronze.png` | 286,523 | #3 Verified Changemaker | Getting Started & Onboarding | Bronze | Complete first 5 verified volunteer hours (5 Hours) |
| 04 | `04_helping_hand_bronze.png` | 261,961 | #4 Helping Hand | Volunteer Hours Milestones | Bronze | Log 10 total verified hours (10 Hours) |
| 05 | `05_heart_of_gold_silver.png` | 229,504 | #5 Heart of Gold | Volunteer Hours Milestones | Silver | Log 25 total verified hours (25 Hours) |
| 06 | `06_dedicated_pillar_gold.png` | 259,089 | #6 Dedicated Pillar | Volunteer Hour Milestones | Gold | Log 50 total verified hours (50 Hours) |
| 07 | `07_century_servant_platinum.png` | 206,888 | #7 Century Servant | Volunteer Hours Milestones | Platinum | Log 100 total verified hours (100 Hours) |
| 08 | `08_point_collector_bronze.png` | 255,468 | #8 Point Collector | Points & Leaderboard | Bronze | Earn 200 total points in point ledger (200 Points) |
| 09 | `09_momentum_maker_silver.png` | 219,410 | #9 Momentum Maker | Points & Leaderboard | Silver | Earn 500 total points in point ledger (500 Points) |
| 10 | `10_top_10_trailblazer_gold.png` | 231,643 | #10 Top 10 Trailblazer | Points & Leaderboard | Gold | Finish a quarter in Top 10 in Leaderboard (10 Rank Top 10) |
| 11 | `11_impact_champion_platinum.png` | 272,866 | #11 Impact Champion | Points & Leaderboard | Platinum | Reach #1 on the leaderboard (1 Rank Top #1) |
| 12 | `12_steady_stepper_bronze.png` | 236,174 | #12 Steady Stepper | Consistency & Streaks | Bronze | Attend 1 event/month for 3 consecutive months (3 Months) |
| 13 | `13_unstoppable_silver.png` | 240,727 | #13 Unstoppable | Consistency & Streaks | Silver | Attend >=1 event/month for 6 consecutive months (6 Months) |
| 14 | `14_evergreen_volunteer_gold.png` | 315,541 | #14 Evergreen Volunteer | Consistency & Streaks | Gold | Attend >=1 event/month for 12 consecutive months (12 Months) |
| 15 | `15_mentors_touch_silver.png` | 216,005 | #15 Mentor's Touch | Event & Role Specific | Silver | Participate 3 events in School visit, Mock interviews, Career Guidance Session (3 Events) |
| 16 | `16_event_dynamo_silver.png` | 260,380 | #16 Event Dynamo | Event & Role Specific | Silver | Volunteer 3+ different Event categories (3 Event Categories) |
| 17 | `17_early_bird_bronze.png` | 271,505 | **Missing from 10-page PDF** | *(Event & Role Specific)* | *(Bronze)* | *(Not in PDF — time-sensitive registration)* |
| 18 | `18_campus_connector_gold.png` | 225,321 | **Missing from 10-page PDF** | *(Event & Role Specific)* | *(Gold)* | *(Not in PDF — organization/campus volunteering)* |
| 19 | `19_corporate_catalyst_gold.png` | 249,958 | #17 Corporate Catalyst | Event & Role Specific | Gold | Complete 3+ Career Guidance Session (3 Career Guidance Events) |
| 20 | `20_community_impact_bonus.png` | 311,208 | **Not in PDF (Bonus 20th asset)** | — | — | — |

---

## 5. Gaps & Conflicts Requiring Clarification

1. **Missing Badges in PDF (#17 Early Bird, #18 Campus Connector) & Missing Spreadsheet**:
   - The supplied `Digital Badges Doc.pdf` has 10 pages and stops at Badge #17 (`Corporate Catalyst`), even though the PDF introduction states *"We have defined a total of 19 badges"* and the ZIP archive has artwork `17_early_bird_bronze.png`, `18_campus_connector_gold.png`, `19_corporate_catalyst_gold.png`, and `20_community_impact_bonus.png`.
   - No badge spreadsheet (`.xlsx`/`.csv`) is present in the project or Downloads folder to reconcile point target differences or supply exact criteria for `Early Bird` and `Campus Connector`.
2. **Point Target Conflicts (PDF vs Spreadsheet)**:
   - The PDF specifies `200` points for *Point Collector* and `500` points for *Momentum Maker*. Per Phase 3 instructions, if the spreadsheet has different targets, we must not silently choose one without confirmation.
3. **Event Category Mismatch (`Career Guidance Session`)**:
   - Badges #15 (*Mentor's Touch*) and #17/#19 (*Corporate Catalyst*) reference `"Career Guidance Session"`, whereas `events.category` currently only supports `'SCHOOL_VISIT'`, `'BGV'`, `'ADMISSIONS'`, `'MOCK_INTERVIEW'`, `'PANEL_INTERVIEW'`, `'OTHER'`. We need confirmation whether to add `'CAREER_GUIDANCE'` to `events.category` or map it to `'PANEL_INTERVIEW'`/`'OTHER'`.
4. **Evaluation Scopes**:
   - Confirm whether *Point Collector* and *Momentum Maker* are `LIFETIME` or `CALENDAR_YEAR`, and whether *Impact Champion* (`#1` on leaderboard) is `LIFETIME` (upon reaching #1) or `QUARTER`/`MONTH`.

---

## 6. Recommended Implementation Architecture

1. **Assets**: Bundle the 19 (or 20) original PNG files directly in `mobile/assets/badges/` (keeping exact original 3D artwork, using `ColorFiltered` grayscale/muted matrix for Locked state, full color for Earned state, and a subtle progress ring/bar overlay for In-Progress state).
2. **Database (Alembic Migration)**:
   - Extend `achievement_definitions` with `tier`, `target_unit`, `evaluation_scope`, `criteria_config` (JSONB), `sort_order`, `updated_at`, and expanded `criteria_type` values.
   - Extend `volunteer_achievements` with `achievement_value`, `evaluation_period`, `evidence_metadata` (JSONB), `status` (`EARNED`/`REVOKED`), `revoked_at`, `revoked_by_user_id`, `revocation_reason`, and period-aware uniqueness.
3. **Evaluation Engine (`AchievementEvaluationService`)**:
   - Strategy-based evaluators for all 10 criteria types: `ONBOARDING_APPROVED`, `FIRST_EVENT`, `CUMULATIVE_HOURS`, `CUMULATIVE_POINTS`, `LEADERBOARD_RANK`, `CONSECUTIVE_MONTH_STREAK`, `EVENT_CATEGORY_DIVERSITY`, `CATEGORY_EVENT_COUNT`, `EARLY_REGISTRATION`, `ORGANIZATION_VOLUNTEERING`.
   - Hooked into: application approval, event registration, event completion/points awarding, and periodic/scheduled leaderboard & streak evaluation.
4. **APIs**:
   - Volunteer: `GET /gamification/achievements/me` (with `cycle_year` & `category` filters + live progress), `GET /gamification/achievements/{badge_id}` (detail + qualifying evidence).
   - Admin: `GET /admin/achievements`, `PATCH /admin/achievements/{id}` (activate/deactivate), `GET /admin/achievements/{id}/awards`, `POST /admin/achievements/awards/{award_id}/revoke` (auditable correction).
5. **Flutter UI**:
   - Add an **Achievements** tab to `ProfileScreen` (and keep `/achievements` route working), grouped by the 5 mentor categories, displaying all 19 badges with original PNG artwork, Locked/In-Progress/Earned states, progress bars, tier pills, and detailed modal with criteria & evidence.
