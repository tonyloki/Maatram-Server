# Maatram Digital Badge System — 19-Badge Rules Verification Matrix

**Commit Audited**: `b990245` + Audit Hardening Fixes  
**Database**: Supabase PostgreSQL (`alembic_version = f1a2b3c4d5e6`) + SQLite Test Suite  

---

## 1. Source of Truth & Conflict Resolution
All 19 badges were reconciled across `Digital Badges Doc.pdf` (10 pages, 17 badges), the mentor's 18-row spreadsheet (`BDG-01`..`BDG-19`, omitting `BDG-18`), and `Maatram_Volunteer_Badges_3D_NoBG_NoText_v2.zip` (20 PNGs, using `01`–`19`).

Disputed rules resolved via explicit user approval:
- **BDG-08 Point Collector**: `200` points (PDF) over `500` (Spreadsheet).
- **BDG-09 Momentum Maker**: `500` points (PDF) over `1,500` (Spreadsheet).
- **BDG-16 Event Dynamo**: `3` distinct event categories (PDF) over `5` (Spreadsheet).
- **BDG-15 Mentor's Touch & BDG-19 Corporate Catalyst**: PDF criteria (`SCHOOL_VISIT`, `MOCK_INTERVIEW`, `CAREER_GUIDANCE`) with `CAREER_GUIDANCE` added to `events.category`.
- **BDG-18 Campus Connector**: Included in 19-badge catalogue (`3` verified events with campus/college affiliation).

---

## 2. Badge-by-Badge Verification Table

| Badge | Definition correct | Artwork correct | Rule correct | Trigger works | Progress correct | Award persists |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `BDG-01` First Spark | Yes (`STARTER`, `LIFETIME`) | `01_first_spark_starter.png` | `ONBOARDING_APPROVED` (`user.status == APPROVED` & `app.status == APPROVED`) | `approve_application` + `PROFILE_SYNC` | `0/1` or `1/1` Profile | Yes (`uq_volunteer_achievement_period`) |
| `BDG-02` Icebreaker | Yes (`STARTER`, `LIFETIME`) | `02_icebreaker_starter.png` | `FIRST_EVENT` (`COUNT(DISTINCT event_id) >= 1` from `EVENT_COMPLETION`) | `complete_and_award_event` | `0/1` or `1/1` Events | Yes |
| `BDG-03` Verified Changemaker | Yes (`BRONZE`, `LIFETIME`) | `03_verified_changemaker_bronze.png` | `TOTAL_HOURS >= 5.00` (verified ledger only) | `complete_and_award_event` | `current / 5 Hours` | Yes |
| `BDG-04` Helping Hand | Yes (`BRONZE`, `LIFETIME`) | `04_helping_hand_bronze.png` | `TOTAL_HOURS >= 10.00` | `complete_and_award_event` | `current / 10 Hours` | Yes |
| `BDG-05` Heart of Gold | Yes (`SILVER`, `LIFETIME`) | `05_heart_of_gold_silver.png` | `TOTAL_HOURS >= 25.00` | `complete_and_award_event` | `current / 25 Hours` | Yes |
| `BDG-06` Dedicated Pillar | Yes (`GOLD`, `LIFETIME`) | `06_dedicated_pillar_gold.png` | `TOTAL_HOURS >= 50.00` | `complete_and_award_event` | `current / 50 Hours` | Yes |
| `BDG-07` Century Servant | Yes (`PLATINUM`, `LIFETIME`) | `07_century_servant_platinum.png` | `TOTAL_HOURS >= 100.00` | `complete_and_award_event` | `current / 100 Hours` | Yes |
| `BDG-08` Point Collector | Yes (`BRONZE`, `LIFETIME`) | `08_point_collector_bronze.png` | `TOTAL_POINTS >= 200.00` (PDF approved) | `complete_and_award_event` | `current / 200 Points` | Yes |
| `BDG-09` Momentum Maker | Yes (`SILVER`, `LIFETIME`) | `09_momentum_maker_silver.png` | `TOTAL_POINTS >= 500.00` (PDF approved) | `complete_and_award_event` | `current / 500 Points` | Yes |
| `BDG-10` Top 10 Trailblazer | Yes (`GOLD`, `QUARTER`) | `10_top_10_trailblazer_gold.png` | `LEADERBOARD_RANK <= 10` in finalized quarter | `POST /admin/achievements/evaluate-period` | Rank vs Top 10 | Yes (`YYYY-Qn` period) |
| `BDG-11` Impact Champion | Yes (`PLATINUM`, `MONTH`) | `11_impact_champion_platinum.png` | `LEADERBOARD_RANK == 1` in finalized month | `POST /admin/achievements/evaluate-period` | Rank vs Top #1 | Yes (`YYYY-MM` period) |
| `BDG-12` Steady Stepper | Yes (`BRONZE`, `ROLLING_PERIOD`) | `12_steady_stepper_bronze.png` | `STREAK_MONTHS >= 3` (event timezone `Asia/Kolkata`) | `complete_and_award_event` | `streak / 3 Months` | Yes |
| `BDG-13` Unstoppable | Yes (`SILVER`, `ROLLING_PERIOD`) | `13_unstoppable_silver.png` | `STREAK_MONTHS >= 6` (consecutive months) | `complete_and_award_event` | `streak / 6 Months` | Yes |
| `BDG-14` Evergreen Volunteer | Yes (`GOLD`, `ROLLING_PERIOD`) | `14_evergreen_volunteer_gold.png` | `STREAK_MONTHS >= 12` (consecutive months) | `complete_and_award_event` | `streak / 12 Months` | Yes |
| `BDG-15` Mentor's Touch | Yes (`SILVER`, `LIFETIME`) | `15_mentors_touch_silver.png` | `CATEGORY_EVENTS >= 3` (`SCHOOL_VISIT`, `MOCK_INTERVIEW`, `CAREER_GUIDANCE`) | `complete_and_award_event` | `matched / 3 Events` | Yes *(Note 1)* |
| `BDG-16` Event Dynamo | Yes (`SILVER`, `LIFETIME`) | `16_event_dynamo_silver.png` | `EVENT_DIVERSITY >= 3` distinct categories (PDF approved) | `complete_and_award_event` | `distinct / 3 Categories` | Yes |
| `BDG-17` Early Bird | Yes (`BRONZE`, `LIFETIME`) | `17_early_bird_bronze.png` | `EARLY_REGISTRATION >= 3` within 24h of publication | `register_volunteer` | `early / 3 Sign-ups` | Yes |
| `BDG-18` Campus Connector | Yes (`GOLD`, `LIFETIME`) | `18_campus_connector_gold.png` | `ORGANIZATION_VOLUNTEERING >= 3` (campus affiliation + verified events) | `complete_and_award_event` | `events / 3 Events` | Yes |
| `BDG-19` Corporate Catalyst | Yes (`GOLD`, `LIFETIME`) | `19_corporate_catalyst_gold.png` | `CATEGORY_EVENTS >= 3` (`CAREER_GUIDANCE`) | `complete_and_award_event` | `matched / 3 Career Guidance Events` | Yes *(Note 1)* |

> **Note 1 (Evidence Granularity)**: `BDG-15` and `BDG-19` currently evaluate verified attendance at events in the designated categories (`SCHOOL_VISIT`, `MOCK_INTERVIEW`, `CAREER_GUIDANCE`). If Maatram later requires per-volunteer role-assignment evidence within an event (e.g., distinguishing a mentor from a coordinator at the same `CAREER_GUIDANCE` event), an explicit `event_registrations.assigned_role` field should be added.
